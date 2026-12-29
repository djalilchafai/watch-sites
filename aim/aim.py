#!/usr/bin/env python3
"""English-language AI/maths watch for cron; Python >= 3.11, standard library only.

Codex performs the research and the synthesis, confined by bubblewrap so that
it cannot read private files; this program validates their structure, writes
the public HTML, and keeps sources, state and logs in a separate private
directory. No files are transferred over the network.
This file is the command; the modules next to it do the work (see "Modules" in README.md).
Data depend neither on their location nor on the cwd.
Automated validation is not a check of facts or proofs.
"""
import argparse
import fcntl
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]  # the modules of AIM, then the one shared by the three sites
import daily  # noqa: E402
import digests  # noqa: E402
import edition_files  # noqa: E402
import engines  # noqa: E402
import history  # noqa: E402
import html_pages  # noqa: E402
import private_files  # noqa: E402
import prompts  # noqa: E402
import source_list  # noqa: E402
import watch_common  # noqa: E402


def initialize(root):
    private_files.check_private_paths(root)
    config = private_files.runtime_config(root)
    logs = private_files.logs_directory(root, config)
    public = private_files.output_directory(root, config)
    # Create the public parents first; do not lock htdocs inside a 0700 parent
    # created during the first initialization of the neighbouring private area.
    private_files.prepare_output_directory(public)
    private_files.prepare_private_directory(root)
    private_files.prepare_logs_directory(logs)
    defaults = {"sources.json": private_files.dumps(source_list.SOURCES), "prompt.md": prompts.PROMPT}
    for name, content in defaults.items():
        target = root / name
        try:
            with target.open("x", encoding="utf-8") as stream:
                stream.write(content)
                os.fchmod(stream.fileno(), 0o600)
        except FileExistsError:
            pass  # Keep customized settings.
    for name in ("sources.json", "prompt.md"):
        (root / name).chmod(0o600)
    return public


class ErrorCount(logging.Handler):
    """Count the logged errors: they decide the exit code."""
    count = 0

    def emit(self, record):
        self.count += 1


def command_line():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-dir", dest="root", type=Path, required=True,
                        help="Private directory (required)")
    parser.add_argument("--init", action="store_true", help="Initialize without calling Codex")
    parser.add_argument("--output-dir", type=str,
                        help="Public HTML directory (overrides output_dir in settings.json)")
    parser.add_argument("--logs-dir",
                        help="Codex logs directory (settings: logs_dir; default: logs under the private directory)")
    parser.add_argument("--engine", choices=private_files.ENGINES,
                        help="AI that does the research (settings: engine; default: codex)")
    parser.add_argument("--codex-bin",
                        help="Codex executable (settings: codex_bin; default: codex in PATH)")
    parser.add_argument("--claude-bin",
                        help="Claude Code executable (settings: claude_bin; default: claude in PATH)")
    parser.add_argument("--model", help="Model of the engine (settings: model; default: the engine's own)")
    parser.add_argument("--extra-path", action="append", metavar="DIR",
                        help="Directory to add to PATH; repeatable (settings: extra_path)")
    parser.add_argument("--timeout-seconds", type=int,
                        help="Codex timeout, 30 to 7200 seconds (settings: timeout_seconds; default: 1800)")
    parser.add_argument("--demo", action="store_true", help="Create demo.html in output_dir without network or model calls")
    parser.add_argument("--render-only", action="store_true",
                        help="Rebuild the HTML of the latest edition and JSON archives, without calling Codex")
    parser.add_argument("--force", action="store_true",
                        help="Run the Codex research again even if an edition exists today (may make API calls)")
    parser.add_argument("--bootstrap-month", action="store_true",
                        help="Rebuild the previous rolling month day by day, then create the current edition; resumes automatically")
    parser.add_argument("--max-history-days", type=int,
                        help="With --bootstrap-month: cap the new historical calls of this run")
    source_actions = parser.add_mutually_exclusive_group()
    source_actions.add_argument("--list-sources", action="store_true", help="List sources and their IDs, without network")
    source_actions.add_argument("--add-source", nargs="?", const="", metavar="URL_OR_ACCOUNT",
                                help="Add a URL or @account; without argument: interactive input")
    source_actions.add_argument("--update-source", metavar="ID_OR_URL", help="Change the name, address, type or note of a source")
    source_actions.add_argument("--disable-source", metavar="ID_OR_URL", help="Disable a source without deleting it")
    source_actions.add_argument("--enable-source", metavar="ID_OR_URL", help="Re-enable a source")
    parser.add_argument("--source-name", help="With --add-source or --update-source: source name")
    parser.add_argument("--source-note", help="With --add-source or --update-source: selection instructions; empty string to clear")
    parser.add_argument("--source-kind", choices=source_list.SOURCE_KINDS, help="Source type; detected automatically by default")
    parser.add_argument("--source-url", help="With --update-source: new URL or new handle")
    parser.add_argument('--twitter-credentials',
                        help='Private 0600 JSON file containing bearer_token; enables X API collection '
                             '(settings: twitter.credentials, relative to the private directory)')
    parser.add_argument('--twitter-monthly-budget', type=int, metavar='CENTS',
                        help='Local UTC calendar-month budget in USD cents '
                             '(settings: twitter.monthly_budget_cents; default: 500 = $5)')
    parser.add_argument('--twitter-max-posts', type=int,
                        help='Maximum X post reads per research window (settings: twitter.max_posts; default: 30)')
    return parser


def read_options(parser, args, root):
    """The options of this run: the command line, else settings.json, else the defaults."""
    try:
        settings = private_files.private_settings(root)
        twitter = settings.get("twitter", {})
        if not isinstance(twitter, dict):
            raise ValueError("twitter must be a JSON object")
        options = dict(
            logs_dir=private_files.settings_value(args.logs_dir, settings, "logs_dir", "logs", str),
            engine=private_files.settings_value(args.engine, settings, "engine", "codex", str),
            codex_bin=private_files.settings_value(args.codex_bin, settings, "codex_bin", "codex", str),
            claude_bin=private_files.settings_value(args.claude_bin, settings, "claude_bin", "claude", str),
            model=private_files.settings_value(args.model, settings, "model", "", str),
            extra_path=private_files.settings_value(args.extra_path, settings, "extra_path", [], list),
            timeout_seconds=private_files.settings_value(args.timeout_seconds, settings, "timeout_seconds", 1800, int))
        budget = private_files.settings_value(args.twitter_monthly_budget, twitter, "monthly_budget_cents", 500, int)
        max_posts = private_files.settings_value(args.twitter_max_posts, twitter, "max_posts", 30, int)
        # A relative path is taken from the private directory.
        credentials = private_files.settings_value(args.twitter_credentials, twitter, "credentials", "", str)
    except (OSError, ValueError) as exc:
        parser.error(f"settings.json: {exc}")
    if options["engine"] not in private_files.ENGINES:
        parser.error("engine must be one of: " + ", ".join(private_files.ENGINES))
    if not 30 <= options["timeout_seconds"] <= 7200:
        parser.error("--timeout-seconds must be between 30 and 7200")
    private_files.RUNTIME_OPTIONS.update(output_dir=args.output_dir, **options)
    if not 0 <= budget <= 100000 or not 5 <= max_posts <= 1000:
        parser.error('Twitter budget must be 0..100000 cents and max-posts 5..1000')
    private_files.TWITTER_OPTIONS.update(credentials=root / Path(credentials).expanduser() if credentials else None,
                                         budget_cents=budget, max_posts=max_posts)


def manages_sources(args):
    return (args.list_sources or args.add_source is not None or args.update_source is not None
            or args.disable_source is not None or args.enable_source is not None)


def check_combinations(parser, args):
    """Refuse the options that make no sense together."""
    sources_mode = manages_sources(args)
    if args.force and (args.init or args.demo or args.render_only or args.bootstrap_month or sources_mode):
        parser.error("--force is a separate research run; do not combine it with another action")
    if sources_mode and (args.init or args.demo or args.render_only or args.bootstrap_month):
        parser.error("Source management is a separate offline action; do not combine it with an edition or --init")
    if any(value is not None for value in (args.source_name, args.source_note, args.source_kind)):
        if args.add_source is None and args.update_source is None:
            parser.error("--source-name, --source-note and --source-kind require --add-source or --update-source")
    if args.source_url is not None and args.update_source is None:
        parser.error("--source-url requires --update-source")
    if args.update_source is not None and all(value is None for value in
            (args.source_name, args.source_note, args.source_kind, args.source_url)):
        parser.error("--update-source requires at least one field to change")
    if args.bootstrap_month and (args.init or args.demo or args.render_only):
        parser.error("--bootstrap-month cannot be combined with --init, --demo or --render-only")
    if args.max_history_days is not None:
        if not args.bootstrap_month or not 1 <= args.max_history_days <= 31:
            parser.error("--max-history-days requires --bootstrap-month and an integer between 1 and 31")
    if args.render_only and (args.init or args.demo):
        parser.error("--render-only cannot be combined with --init or --demo")


def main(argv=None):
    parser = command_line()
    args = parser.parse_args(argv)
    root = args.root.expanduser().resolve()
    read_options(parser, args, root)
    check_combinations(parser, args)
    os.umask(0o077)  # Private by default; only HTML files are 0644.
    try:
        private_files.RUNTIME_OPTIONS["output_dir"] = str(private_files.output_directory(root, private_files.runtime_config(root)))
        public = initialize(root)
    except (OSError, ValueError, RuntimeError) as exc:
        print("Initialization failed: " + str(exc), file=sys.stderr)
        return 1
    if private_files.TWITTER_OPTIONS['credentials']:
        credential_path = private_files.TWITTER_OPTIONS['credentials'].resolve()
        project = watch_common.ROOT
        if (credential_path == public or public in credential_path.parents
                or credential_path == project or project in credential_path.parents):
            print('Twitter credentials must be outside the public directory and repository', file=sys.stderr)
            return 1
    errors = ErrorCount(logging.ERROR)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), errors], force=True)
    if "htdocs" in root.parts:
        logging.warning("Private directory under htdocs: %s. A 'Require all denied' .htaccess "
                        "is installed, but its enforcement by the server is NOT verified. "
                        "Apache must allow this directive; Nginx needs a block "
                        "in its configuration. Do not deploy these data without HTTP protection.", root)
    if args.init:
        logging.info("Private directory: %s; public HTML directory: %s; no cron job installed", root, public)
        return 0
    with (root / "private/run.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            logging.error("A run is already in progress; nothing changed")
            return 2
        try:
            if manages_sources(args):
                source_list.manage_sources(root, args)
            elif args.demo:
                now = datetime.now(private_files.PARIS)
                private_files.atomic_write(public / "demo.html", html_pages.page(digests.demo_digest(), now, now, [], demo=True), mode=0o644)
                logging.info("Demo: %s", public / "demo.html")
            elif args.render_only:
                edition_files.render_saved(root)
            else:
                engines.preflight(root)
                if not args.bootstrap_month or history.bootstrap_month(root, max_days=args.max_history_days):
                    daily.update(root, refresh=args.force)
        except Exception as exc:
            logging.exception("Failure: %s", exc)
    # Non-zero as soon as an error was logged, even if an edition was published.
    return 1 if errors.count else 0


if __name__ == "__main__":
    sys.exit(main())
