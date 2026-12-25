# Projects

Planned work, not yet implemented.

## Experimental choice of research engine

Allow Claude Code as an alternative to Codex, selected by an `engine` setting
(`codex` by default, `claude` experimental) and an `--engine` option.

Codex is currently tied in through `run_codex` and `codex_sandbox`:

- `codex exec --output-schema` enforces the edition and lead-review schemas.
- `--json` events let AIM check that a web search actually took place.
- bubblewrap exposes only system directories, the Codex package, `~/.codex` and
  a working directory.

A Claude backend must keep each of these guarantees:

- Structured output: `claude -p --json-schema <schema> --output-format json`
  (the option exists in the installed CLI). Check that the schema is enforced
  and how failures are reported.
- Web search evidence: use `--output-format stream-json` and check for web
  search and fetch tool calls, as for Codex `web_search` events.
- Confinement: allow only web search and fetch (`--allowed-tools`), forbid
  shell, editing and MCP tools, avoid loading local settings and CLAUDE.md
  files, and run inside the same bubblewrap sandbox with `~/.claude` in place
  of `~/.codex`. Use `--no-session-persistence`.
- Authentication and cost: decide between subscription and API key, and add a
  preflight check before any paid call.

Evaluation before any switch: run both engines on the same past windows and
compare the editions on dating and attribution errors, missed primary sources
(Zenodo, HexagonMath, repository tags), overstated claims, and cost. The
edition of 18 December 2026 (evening), corrected on 20 December for
first-version dates missed on Zenodo and HexagonMath, is a useful test case.
