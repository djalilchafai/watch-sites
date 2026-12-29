"""The AI that does the research, Codex or Claude, confined by bubblewrap."""
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

import digests
import edition_files
import private_files
import source_list
import watch_twitter


def web_search_results(events, any_search=False):
    """The web search results in a research log, as {url, text}, whatever the engine.

    Codex logs item.completed events of type web_search with their results.
    Claude Code logs a WebSearch tool call, then a tool result whose structured
    copy (tool_use_result) or text lists links with their titles. With
    any_search, a search without results counts: the result is then [True]."""
    found, searches = [], set()

    def links(value):
        if isinstance(value, dict):
            if isinstance(value.get("url"), str):
                yield value
            for child in value.values():
                yield from links(child)
        elif isinstance(value, list):
            for child in value:
                yield from links(child)
        elif isinstance(value, str) and '"url"' in value:
            for match in re.finditer(r'\{[^{}]*"url"\s*:\s*"[^"]+"[^{}]*\}', value):
                try:
                    yield json.loads(match[0])
                except json.JSONDecodeError:
                    pass

    with events.open(encoding='utf-8', errors='replace') as stream:
        for line in stream:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            item = event.get('item')
            if (event.get('type') == 'item.completed' and isinstance(item, dict)
                    and item.get('type') == 'web_search'):
                if any_search:
                    return [True]
                found.extend(result for result in item.get('results') or [] if isinstance(result, dict))
                continue
            message = event.get('message')
            content = message.get('content') if isinstance(message, dict) else None
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get('type') == 'tool_use' and block.get('name') == 'WebSearch':
                    if any_search:
                        return [True]
                    searches.add(block.get('id'))
                elif block.get('type') == 'tool_result' and block.get('tool_use_id') in searches:
                    found.extend(links([event.get('tool_use_result'), block.get('content')]))
    return found


SYSTEM_DIRECTORIES = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/etc", "/opt")
SANDBOX_ENVIRONMENT = ("LANG", "SSL_CERT_FILE", "SSL_CERT_DIR",
                       "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
                       "http_proxy", "https_proxy", "all_proxy", "no_proxy")
# Credentials an engine may take from the environment, passed only to that engine.
ENGINE_ENVIRONMENT = {"codex": ("CODEX_HOME", "OPENAI_API_KEY"),
                      "claude": ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")}


def engine_state(engine):
    """The engine's own state directory (sign-in, settings), writable in the sandbox.

    Claude gets a directory of its own, not ~/.claude, which holds the person's
    conversations and settings: sign in once with
    CLAUDE_CONFIG_DIR=<this directory> claude, or set CLAUDE_CODE_OAUTH_TOKEN
    (claude setup-token) or ANTHROPIC_API_KEY. A set ANTHROPIC_API_KEY takes
    precedence over a subscription sign-in and is billed per token."""
    home = Path.home()
    if engine == "codex":
        return Path(os.environ.get("CODEX_HOME") or home / ".codex").resolve()
    state = Path(os.environ.get("XDG_STATE_HOME") or home / ".local/state")
    return (state / "aim" / "claude").resolve()


def engine_sandbox(config, work):
    """The bubblewrap command that confines the research engine, up to its executable, and its environment.

    The engine reads web pages that may try to instruct it, so it must not be
    able to read private files. Inside the sandbox it sees only: the system
    directories, read-only; its own program, read-only; its state directory
    and the working directory, both writable; an empty /tmp. The rest of the
    home directory, the private directory and its credentials do not exist
    there. The network stays open: the engine needs it.
    """
    engine = config["engine"]
    if engine not in private_files.ENGINES:
        raise RuntimeError("Unknown engine: %s (choose %s)" % (engine, ", ".join(private_files.ENGINES)))
    name = engine.capitalize()
    path = os.pathsep.join([os.path.expanduser(p) for p in config["extra_path"]]
                           + [os.environ.get("PATH", ""), "/usr/local/bin"])
    bwrap = shutil.which("bwrap", path=path)
    if not bwrap:
        raise RuntimeError("bubblewrap (bwrap) not found; install it: %s runs only inside this sandbox" % name)
    executable = shutil.which(os.path.expanduser(config[engine + "_bin"]), path=path)
    if not executable:
        raise RuntimeError("%s not found; use --%s-bin or --extra-path" % (name, engine))
    executable = Path(executable).resolve()
    home = Path.home()
    # An npm installation is a script inside its package: the engine needs the whole package.
    program = next((folder for folder in executable.parents
                    if (folder / "package.json").is_file() and home in folder.parents), executable)
    state = engine_state(engine)
    if engine == "claude":
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
    resolver = Path("/etc/resolv.conf").resolve()  # Often a link to a file outside /etc.
    command = [bwrap, "--unshare-all", "--share-net", "--die-with-parent"]
    for folder in SYSTEM_DIRECTORIES + (str(resolver),):
        command += ["--ro-bind-try", folder, folder]
    command += ["--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
                "--ro-bind", str(program), str(program), "--bind", str(state), str(state),
                "--bind", str(work), str(work), "--chdir", str(work), "--", str(executable)]
    environment = {"PATH": path, "HOME": str(home)}
    environment.update((name, os.environ[name]) for name in SANDBOX_ENVIRONMENT + ENGINE_ENVIRONMENT[engine]
                       if name in os.environ)
    if engine == "claude":
        environment.update(CLAUDE_CONFIG_DIR=str(state), DISABLE_AUTOUPDATER="1",
                           CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", CLAUDE_CODE_DISABLE_CLAUDE_MDS="1")
    return command, environment


def preflight(root):
    """Every check that costs nothing, before the paid X and research calls."""
    config = private_files.runtime_config(root)
    if private_files.TWITTER_OPTIONS['credentials']:
        watch_twitter.twitter_credentials(private_files.TWITTER_OPTIONS['credentials'])
    source_list.source_prompt_entries(root)
    (root / "prompt.md").read_text(encoding="utf-8")
    latest = root / "private/latest.json"
    if latest.exists():
        edition_files.validate_record(private_files.load(latest))
    edition_files.saved_editions(root)
    public = private_files.output_directory(root, config)
    for folder in (public, public / "archives", root / "private", private_files.logs_directory(root, config)):
        with tempfile.TemporaryFile(dir=folder):
            pass  # The directory is writable.
    with tempfile.TemporaryDirectory(prefix="aim-") as work:
        command, environment = engine_sandbox(config, Path(work))
        try:
            subprocess.run(command + ["--version"], env=environment, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=60, check=True)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(config["engine"].capitalize() + " does not start inside the bubblewrap sandbox: "
                               + (exc.stderr.strip() or "exit code %d" % exc.returncode)) from None
        except subprocess.TimeoutExpired:
            raise RuntimeError(config["engine"].capitalize()
                               + " does not start inside the bubblewrap sandbox: no answer") from None


def engine_command(config, work, output_schema):
    """The engine's arguments after the sandbox: one non-interactive research run, prompt on stdin."""
    schema = private_files.dumps(output_schema)
    if config["engine"] == "codex":
        (work / "schema.json").write_text(schema, encoding="utf-8")
        # The CLI writes the final output with -o; the agent has no write access.
        command = ["--search", "exec", "--skip-git-repo-check",
                   "--sandbox", "read-only", "-c", 'approval_policy="never"',
                   "--ephemeral", "--json", "--color", "never",
                   "--output-schema", str(work / "schema.json"),
                   "-o", str(work / "response.json")]
    else:
        # Web search and web fetch only: no shell, no file tools, no MCP server.
        command = ["-p", "--output-format", "stream-json", "--verbose", "--json-schema", schema,
                   "--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch,WebFetch",
                   "--permission-mode", "dontAsk", "--strict-mcp-config", "--no-session-persistence"]
    if config.get("model"):
        command += ["--model", config["model"]]
    return command + (["-"] if config["engine"] == "codex" else [])


def claude_response(events):
    """The structured answer of a Claude Code run, from its final result event."""
    result = None
    with events.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict) and event.get("type") == "result":
                result = event
    if result is None:
        raise RuntimeError("Claude produced no result event")
    if result.get("is_error") or result.get("subtype") != "success":
        raise RuntimeError("Claude run failed (%s)" % str(result.get("subtype"))[:80])
    # Without a valid answer, the result has no structured_output field.
    answer = result.get("structured_output")
    if not isinstance(answer, dict):
        raise RuntimeError("Claude produced no JSON response")
    return answer


def run_engine(root, config, prompt, logbase, output_schema=digests.SCHEMA):
    """One paid research call; its events, errors and JSON answer stay in the logs directory."""
    name = config["engine"].capitalize()
    with tempfile.TemporaryDirectory(prefix="aim-") as temporary:
        work = Path(temporary)
        sandbox, environment = engine_sandbox(config, work)
        command = sandbox + engine_command(config, work, output_schema)
        logging.info("%s research; logs: %s.*", name, logbase)
        events = Path(str(logbase) + ".events.jsonl")
        with events.open("wb") as out, Path(str(logbase) + ".stderr.log").open("wb") as err:
            process = subprocess.Popen(command, env=environment, stdin=subprocess.PIPE,
                                       stdout=out, stderr=err, start_new_session=True)
            try:
                process.communicate(prompt.encode("utf-8"), timeout=config["timeout_seconds"])
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                # Also terminate any descendants of the process.
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.communicate(timeout=10)
                except ProcessLookupError:
                    pass
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.communicate()
                raise RuntimeError(name + " run interrupted or timed out")
        if process.returncode:
            raise RuntimeError("%s failed (code %s); see %s.stderr.log" % (name, process.returncode, logbase))
        response = Path(str(logbase) + ".response.json")
        if config["engine"] == "codex":
            if not (work / "response.json").exists():
                raise RuntimeError("Codex produced no JSON response")
            # Paid research: keep the raw answer even if its validation fails later.
            shutil.copyfile(work / "response.json", response)
        else:
            private_files.atomic_write(response, private_files.dumps(claude_response(events)))
    return private_files.load(response)


def research(root, config, prompt, logbase, today):
    """A research call and its digest, cleaned and validated."""
    digest = digests.clean_digest(run_engine(root, config, prompt, logbase), today)
    digests.validate_digest(digest, today)
    if not web_search_results(Path(str(logbase) + ".events.jsonl"), any_search=True):
        # A changed event format in a newer CLI must not cost the edition.
        logging.warning("No web search event in %s.events.jsonl", logbase)
        digest = dict(digest, coverage=digest["coverage"][:59] + [
            "The research log of this edition shows no web search; its coverage could not be confirmed."])
    return digest
