"""The private directory of AIM: its settings, its checks and safe reads and writes."""
import ipaddress
import json
import re
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import watch_common

PARIS = ZoneInfo("Europe/Paris")
# Defaults; settings.json in the private directory overrides them, the command line overrides both.
RUNTIME_OPTIONS = {"engine": "codex", "codex_bin": "codex", "claude_bin": "claude", "model": "",
                   "extra_path": [], "timeout_seconds": 1800, "logs_dir": "logs"}
# The AI that does the research: each one is a command-line agent with web search
# and JSON-schema output, run in the same bubblewrap sandbox.
ENGINES = ("codex", "claude")


def private_settings(root):
    """The private settings.json, or {}."""
    path = root / "settings.json"
    if path.is_symlink():
        raise ValueError("symbolic link not allowed: settings.json")
    if not path.exists():
        return {}
    saved = load(path)
    if not isinstance(saved, dict):
        raise ValueError("settings.json must be a JSON object")
    return saved


def runtime_config(root):
    """The options of this run; output_dir comes from settings.json unless the command line gave it."""
    config = RUNTIME_OPTIONS.copy()
    if config.get("output_dir") is None:
        config["output_dir"] = private_settings(root).get("output_dir")
    return config


def settings_value(cli, settings, key, default, kind):
    value = cli if cli is not None else settings.get(key, default)
    if kind is int and (isinstance(value, bool) or not isinstance(value, int)):
        raise ValueError(f"{key} must be an integer")
    if kind is str and not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    if kind is list and not (isinstance(value, list) and all(isinstance(item, str) for item in value)):
        raise ValueError(f"{key} must be a list of strings")
    return value


# Runtime-only: credentials and CLI settings never enter research context.
TWITTER_OPTIONS = {"credentials": None, "budget_cents": 500, "max_posts": 30}
ENGINE_LOGS = (".events.jsonl", ".stderr.log", ".response.json")  # One set per research call, in the logs directory.
PRIVATE_HTACCESS = """# Managed by aim.py. This directory contains PRIVATE data.
# Apache 2.4 only: the server must honor .htaccess and permit Require.
# This file is not a guarantee of HTTP protection (e.g. Nginx ignores it).
# Keep this file when deploying; verify the actual HTTP access restrictions.
Require all denied
"""


def dumps(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def load(path):
    if path.stat().st_size > 2_000_000:
        raise ValueError("JSON file too large: " + str(path))
    return json.loads(path.read_text(encoding="utf-8"))


atomic_write = watch_common.atomic_write


def output_directory(root, config):
    """Resolve paths and refuse nesting of the public and private areas."""
    raw = config.get("output_dir")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Give a non-empty path in settings.json (output_dir) or with --output-dir")
    public = Path(raw).expanduser()
    if not public.is_absolute():
        public = root / public
    public = public.resolve()
    private = root.resolve()
    if (public == private or public in private.parents or private in public.parents):
        raise ValueError("The public HTML directory and the private directory must be distinct and not nested")
    if private.name == "htdocs":
        raise ValueError("The private directory must not be the htdocs root itself")
    project = watch_common.ROOT
    if public == project or public in project.parents:
        raise ValueError("The public HTML directory must not contain the program")
    archives = public / "archives"
    if archives.is_symlink():
        raise ValueError("symbolic link not allowed: archives subdirectory")
    return public


def logs_directory(root, config):
    """Resolve the private logs directory and forbid any overlap with the HTML."""
    raw = config.get("logs_dir", "logs")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("logs_dir must be a non-empty path")
    logs = Path(raw).expanduser()
    if not logs.is_absolute():
        logs = root / logs
    if logs.is_symlink():
        raise ValueError("symbolic link not allowed: logs directory")
    logs = logs.resolve()
    public = output_directory(root, config)
    if logs == public or logs in public.parents or public in logs.parents:
        raise ValueError("The public HTML directory and the logs directory must be distinct and not nested")
    if logs == root or logs in root.parents:
        raise ValueError("The logs directory must not contain the private directory")
    project = watch_common.ROOT
    if logs == project or logs in project.parents:
        raise ValueError("The logs directory must not contain the program")
    check_private_paths(logs)
    return logs


def prepare_logs_directory(logs):
    check_private_paths(logs)
    logs.mkdir(parents=True, exist_ok=True, mode=0o700)
    logs.chmod(0o700)
    if not (logs / ".htaccess").exists():
        atomic_write(logs / ".htaccess", PRIVATE_HTACCESS)
    else:
        (logs / ".htaccess").chmod(0o600)
    for entry in logs.iterdir():
        if entry.name.endswith(ENGINE_LOGS):
            if entry.is_symlink():
                raise ValueError("symbolic link not allowed in logs directory: " + str(entry))


def check_private_paths(root):
    """Do not follow symbolic links for managed private files."""
    for name in ("settings.json", "sources.json", "prompt.md", "private", "logs", ".htaccess"):
        if (root / name).is_symlink():
            raise ValueError("symbolic link not allowed in private directory: " + name)
    # Do not overwrite an administrator's rules or add Require lines whose
    # authorization semantics could unintentionally become permissive.
    guard = root / ".htaccess"
    if guard.exists():
        if not guard.is_file() or guard.stat().st_size > 16_384:
            raise ValueError("Unrecognized private .htaccess file: " + str(guard))
        directives = [line.strip() for line in guard.read_text(encoding="utf-8").splitlines()
                      if line.strip() and not line.lstrip().startswith("#")]
        if directives != ["Require all denied"]:
            raise ValueError("The existing private .htaccess is not a plain deny rule; "
                             "no data copied. Check it before running again: " + str(guard))


def prepare_private_directory(root):
    check_private_paths(root)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    root.chmod(0o700)
    # Install this before writing/copying any data. It is defense in depth only:
    # filesystem modes and .htaccess cannot certify a remote server's policy.
    guard = root / ".htaccess"
    if not guard.exists():
        atomic_write(guard, PRIVATE_HTACCESS)
    else:
        guard.chmod(0o600)
    for folder in ("private", "logs"):
        target = root / folder
        target.mkdir(exist_ok=True, mode=0o700)
        target.chmod(0o700)


def prepare_output_directory(public):
    """Readable HTML directories; permissions of pre-existing parents are unchanged."""
    for target in (public, public / "archives"):
        missing = []
        current = target
        while not current.exists():
            missing.append(current)
            current = current.parent
        for folder in reversed(missing):
            folder.mkdir(mode=0o755, exist_ok=True)
            folder.chmod(0o755)
        if not target.is_dir():
            raise ValueError("Expected a public HTML directory: " + str(target))
        target.chmod(0o755)


def safe_url(value):
    if not isinstance(value, str) or len(value) > 3000:
        raise ValueError("URL missing or too long")
    if re.search(r'[\s<>"\\\x00-\x1f]', value):
        raise ValueError("Forbidden character in URL")
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Only absolute HTTP(S) links are allowed")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Credentials not allowed in URL")
    host = parts.hostname.lower().rstrip(".")
    if "." not in host or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local link refused")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise ValueError("Private IP address refused")
    _ = parts.port  # Checks the port format.
    return value
