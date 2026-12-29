# AIM · AI & Maths Watch

AIM publishes an English-language daily digest of research news on AI for
mathematics. A standalone Python script collects sources, asks an AI agent (the
Codex CLI by default, or Claude Code) to research and synthesize them, and publishes static HTML pages with an archive.

AIM, AMW and TCW, three sister watch sites, live in [one repository](../README.md) and are
presented in [this blog post](https://djalil.chafai.net/blog/2026/12/20/aim-amw-tcw/).

![AIM layout preview built with --demo, with fictional content](docs/screenshot.png)

AIM requires Python 3.11 or later on Linux, the Codex CLI or Claude Code, and
[bubblewrap](https://github.com/containers/bubblewrap) (`bwrap`; on Debian:
`apt install bubblewrap`). Chromium or Google Chrome is optional (on Debian:
`apt install chromium`): without it, the websites that need JavaScript are
reported as unreadable. The script uses only the standard library. It is
released under the [MIT licence](../LICENSE).

## Modules

`aim.py` is the command: it reads the options and starts the work. Each other file does one thing.

- `daily.py`: the edition of the day; `history.py`: the rebuilding of past days
- `watch_websites.py`, `watch_github.py`, `watch_twitter.py`, `watch_bluesky.py`, `watch_mastodon.py`:
  what the program reads itself, before the engine
- `prompts.py`: the instructions given to the engine; `engines.py`: Codex or Claude, and its sandbox
- `digests.py`: what a digest is, its validation; `research_leads.py`: what the engine left out, reviewed
- `source_list.py`: the sources and the lab table; `private_files.py`: the private directory
- `edition_files.py`: the saved editions; `html_pages.py`, `page.css`, `page.js`: the public pages

## Local settings

Configuration, state, credentials and logs stay in an owner-only private
directory, outside the repository and outside the published site:

```text
site/
├── htdocs/aim/          public pages, served at /aim/
└── aim-private/         owner-only (0700)
    ├── settings.json    {"output_dir": "../htdocs/aim"}
    ├── sources.json     research sources, created by --init
    ├── cron.log         log of the last runs (0600)
    └── …                saved editions, Codex logs, optional X credentials
```

[`settings.example.json`](settings.example.json) shows the settings. Only
`output_dir`, the public target, is required; relative paths are resolved from
the private directory.

| Key | Meaning | Default |
|---|---|---|
| `output_dir` | Public HTML directory | required |
| `engine` | AI that does the research: `codex` or `claude` | `codex` |
| `codex_bin` | Codex executable | `codex` in PATH |
| `claude_bin` | Claude Code executable | `claude` in PATH |
| `model` | Model of the engine | the engine's own |
| `extra_path` | Directories added to PATH | `[]` |
| `timeout_seconds` | Timeout of a research call, 30 to 7200 | 1800 |
| `logs_dir` | Research logs directory | `logs` |
| `twitter.credentials` | X credentials file, see below | none: no X requests |
| `twitter.monthly_budget_cents` | X budget per calendar month, USD cents | 500 |
| `twitter.max_posts` | X post reads per research window | 30 |

Each key has a command-line option that overrides it for one run: `--output-dir`,
`--engine`, `--codex-bin`, `--claude-bin`, `--model`, `--extra-path`, `--timeout-seconds`, `--logs-dir`,
`--twitter-credentials`, `--twitter-monthly-budget` and `--twitter-max-posts`.

```sh
git clone https://github.com/djalilchafai/watch-sites.git /absolute/path/to/watch-sites
install -d -m 0700 /absolute/path/to/site/aim-private
install -m 0600 /absolute/path/to/watch-sites/aim/settings.example.json /absolute/path/to/site/aim-private/settings.json
/usr/bin/python3 /absolute/path/to/watch-sites/aim/aim.py --init --private-dir /absolute/path/to/site/aim-private
/usr/bin/python3 /absolute/path/to/watch-sites/aim/aim.py --demo --private-dir /absolute/path/to/site/aim-private
```

`--demo` writes a fictional `demo.html` without network or model calls.

## Research engines

Both engines run in the same bubblewrap sandbox, with the same prompts, JSON
schema and validation. Each one sees only the system directories (read-only),
its own program (read-only), its state directory and a temporary working
directory; the rest of the home directory and the private directory do not exist
there.

- **Codex** (`"engine": "codex"`, the default) runs `codex exec` with web search
  and `--output-schema`. Its state directory is `~/.codex` (or `$CODEX_HOME`).
- **Claude Code** (`"engine": "claude"`) runs `claude -p` with only the
  `WebSearch` and `WebFetch` tools, no MCP server, `--json-schema`, and no saved
  session. Its state directory is `~/.local/state/aim/claude`, not `~/.claude`,
  which holds your conversations. Sign in once with
  `CLAUDE_CONFIG_DIR=$HOME/.local/state/aim/claude claude`, or give the cron job
  `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) or `ANTHROPIC_API_KEY`. A
  set `ANTHROPIC_API_KEY` takes precedence over a subscription and is billed per
  token. Only these variables reach the sandbox.

Web search results in the engine's log feed the lead review, whatever the engine.

## Daily publication with cron

[`aim-cron.sh`](aim-cron.sh) takes the private directory and passes any other
options to `aim.py`. Adapt [`crontab.example`](crontab.example) and add it
with `crontab -e`:

```cron
31 6 * * * /absolute/path/to/watch-sites/aim/aim-cron.sh /absolute/path/to/site/aim-private >> /absolute/path/to/site/aim-private/cron.log 2>&1
```

If the web server is another machine, append your synchronization command to
the same line, for example `; unison PROFILE -batch`. A page whose content did
not change is not rewritten, so only the new pages are synchronized.

A daily run makes at most two Codex calls, the research and the review of
priority leads, each limited by `timeout_seconds`: it lasts at most about twice
that, one hour with the default.

The exit code is 0 only when nothing went wrong. It is not 0 when another run
holds the lock, when the run failed, or when an edition was published although
an error was logged on the way, for example an unreadable X budget state.

## Checks before paying, and the Codex sandbox

Before any paid call (X API, Codex), AIM checks everything that is free: the
settings, the sources, every saved edition, that the public and private
directories are writable, that `bwrap` and Codex are installed, and that
`codex --version` runs inside the sandbox. A failed check stops the run.

Codex reads web pages that may try to give it instructions, so AIM runs it
inside bubblewrap. There Codex sees only the system directories (read-only),
its own program (read-only), its state directory `~/.codex` (or `CODEX_HOME`)
and an empty working directory. The rest of the home directory, the private
directory and the X credentials do not exist for it. It keeps network access
and receives only these environment variables: `PATH`, `HOME`, `LANG`,
`CODEX_HOME` and the proxy and certificate variables. Log in beforehand with
`codex login`; an API key in the environment is not passed on. If Codex needs
Node.js, Node.js must be installed outside the home directory.

Codex's JSON answers are validated entry by entry: an entry or a source link
with invalid data is dropped with a warning in the log, and the rest is
published. The raw answers are kept with the Codex logs.

The header gives the number of entries, or says "No substantive news found",
and beside it what AIM read itself, channel by channel, as fractions counted by
the program: for example `GH 22/22 · Web 24/34 · X 19/19 · BS 6/6 · MA 4/4`
(GitHub, websites, X, Bluesky, Mastodon; hovering shows the full name and the
count in words). Web counts the websites of the sources and of the labs that
the program could read just before the research. A page almost empty without
JavaScript is read again with a headless browser, if `chromium` or
`google-chrome` is installed (optional), and its text is given to the research.
The research also receives the list of the unreadable websites, each with its
cause (HTTP error, timeout, little text). It is not a record of the pages the
research opened. Each
channel has its colour; a channel not fully read is shown in orange, and a click
on it lists the organizations or accounts not read, with a link to the coverage
notes. An
account cut short after its first page counts as read; X appears only when
credentials are configured. When the model judges the research itself limited,
a "Limited" mark links to the coverage notes. It follows
rules that the program adds to every daily prompt, existing `prompt.md` files
included: only a concrete failure in the run (an interrupted collection, an
exhausted budget, a known truncation) counts. Standing limitations, such as lab
pages that need JavaScript, are listed in the coverage notes. Editions saved
before these counts keep their former badge ("Partial coverage").

## Research and options

Before daily or historical synthesis, the script reads configured Bluesky and
Mastodon feeds through their public APIs without credentials, including handles
in legacy source entries (`@handle.bsky.social`, `@user@server`,
`https://server/@user`). A Bluesky feed stops after a page entirely older than
the window. Mastodon pages
often need JavaScript, which Codex's web search cannot run; the server's API does
not. It passes dated posts and collection limitations to Codex. Reads are bounded,
for each network, to 10 accounts, 3 pages (300 Bluesky or 120 Mastodon posts) per
account, 10 seconds per request, and a 60-second collection budget. Replies,
reposts, boosts and pinned posts are excluded; historical coverage can be incomplete. Failures become coverage gaps and do not
stop other research. HTML-only rebuilds make no feed requests.

X collection is optional and uses the official paid API, not browser automation.
Without a credential parameter, X handles remain search leads and timeline access
is reported as unavailable. Normal X Premium subscriptions are not required.
Mastodon sources can be kept as research leads, but are not currently collected
through a direct API feed.

```sh
python3 aim.py --help
```

Keep private configuration, state, and logs outside the public HTML directory
and outside this repository. The script can be run periodically using cron.
See `--help` for source management, HTML rebuilding, and historical editions.

Default research sources include OpenAI, Anthropic, Google DeepMind, Terence Tao's
Bluesky and Mastodon accounts, the free Bluesky and Mastodon accounts of Timothy
Gowers, Daniel Litt, Lean and Epoch AI (besides their X accounts, where they post
most), Kevin Buzzard's Xena blog, Quanta Magazine
(including its Transformation dispatch on mathematics and AI), Nature's mathematics
news, SCMP's China science coverage, The Chosun Daily's English industry coverage,
and the benchmarks of AI for mathematics: First Proof, Epoch AI's FrontierMath,
MathArena, PutnamBench and the Erdős Problems site.
Selection focuses on AI for mathematical research, including research alliances and
institutional initiatives, with announcements checked against primary sources.
These defaults apply to newly initialized installations; existing `sources.json`
files are preserved. Use `--add-source` to add these outlets to an existing installation.

After changing the webpage interface, use `--render-only` to rebuild the latest page,
archive pages, and archive browser from saved editions without calling Codex.
A saved edition is required:

```sh
python3 aim.py --render-only --private-dir /path/to/private-data
```

When the sister watch sites [AMW](../amw/) or
[TCW](../tcw/) are published next to the output directory
(`../amw/index.html`, `../tcw/index.html`), the header links to them; otherwise
nothing is shown. The links follow at the next rendering. ▲ opens the archive
browser (a calendar, and a search through every edition), ◀ and ▶ lead to the
previous and next edition, and the search box filters the entries of the page.

Formulas written between dollars in a digest (`$n$`, `$n^{1-\varepsilon}$`) are
rendered by MathJax, loaded from jsDelivr only in pages that have one. A dollar
amount (`$240 per question`, `$6,300`, `$10M`) is not a formula and stays text.

Ordinary runs skip research when today's edition already exists, including an
edition with partial coverage. Use `--force` to recreate today's page with fresh
research over the original coverage window. Earlier entries from today remain
eligible for inclusion; saved entries are retained when the refresh finds no
replacement, up to the six-entry edition limit. Matching titles or source URLs
allow fresh entries to replace older ones, including corrections. Earlier
editions remain archived. `--force` calls Codex and may use paid X reads; keep
it out of the normal daily cron entry:

```sh
python3 aim.py --force --private-dir /path/to/private-data
```

`--private-dir` is mandatory for every run, including initialization and
offline actions; the public target comes from `output_dir` in `settings.json`
or from `--output-dir`. `--help` can be used without them. The public HTML and
private data directories must be separate and must not contain one another.

Application messages go to stdout; argument and initialization errors go to
stderr. The script does not create a rotating application log. For cron, redirect
both streams to a private log file as shown in the example, and arrange rotation
if needed. The script sets its own private-file umask.

Codex's events, errors and JSON answers are kept for 30 days in `logs/` under the
private directory; `logs_dir` or `--logs-dir` changes this location. The logs
directory must not overlap the public HTML directory. The inherited PATH is used
unless extended with `extra_path` or `--extra-path`.


## Codex model-cache errors

If a private `*.stderr.log` contains
`failed to load models cache: missing field base_instructions` (with backticks
around the field name in the actual message), Codex could not read its cached
model metadata. This message alone does not establish that synthesis failed:
AIM checks the Codex exit status and validates its output separately.

Check the executable selected by cron, including any `--codex-bin` or
`--extra-path` options, and run that executable with `--version`. Different
Codex clients sharing a home directory may expect different cache formats.
Matching version numbers alone do not rule out a cache schema incompatibility.

To try regenerating the cache, first stop Codex clients and pause overlapping
AIM research runs. Move the cache aside, preserving a backup:

```sh
mv "${CODEX_HOME:-$HOME/.codex}/models_cache.json" \
   "${CODEX_HOME:-$HOME/.codex}/models_cache.json.bak-$(date +%Y%m%d%H%M%S)"
```

Restart Codex, then check the next research run's private logs. If the same
error returns, regeneration did not resolve the schema incompatibility; check
the CLI and any editor integration for compatible updates. AIM does not
modify Codex's shared cache or insert missing model instructions.

## Priority research announcements

AIM checks first-party research and news channels for Google DeepMind, OpenAI,
Anthropic, Mistral AI, and major Chinese AI labs. The list includes DeepSeek,
Alibaba Qwen, Moonshot AI, Zhipu AI, MiniMax, ByteDance Seed, Tencent Hunyuan,
Baidu ERNIE, StepFun, Shanghai AI Laboratory, Xiaomi MiMo, Meituan LongCat,
Huawei Pangu, Ant Group, 01.AI, and Baichuan AI. It also checks the Yau Laboratory
Alliance for Mathematics and Artificial Intelligence and MathonAI.

AIM searches first-party channels in the source language where useful and applies
its editorial standard to any research team. It prioritizes substantive
mathematics announcements and follows them to the underlying paper, proof, data,
or code where available. It distinguishes lab claims from independent evidence.
The channel list applies to existing installations as well as new ones.

As an additional discovery channel, daily research checks the public GitHub
organizations of the priority research labs: the large labs that publish
mathematics research first (Google DeepMind, OpenAI, Anthropic, DeepSeek,
ByteDance Seed, InternLM), then the mathematics labs (Project Numina, Axiom,
Harmonic, Math, Inc.), then the other large labs (Qwen, Kimi, Mistral, and so on). Many lab websites need JavaScript, which Codex cannot
run; their GitHub organizations carry the same releases. Add an organization URL
such as `https://github.com/leanprover` with `--add-source` to check it too; a
disabled organization entry removes a lab's organization. AIM checks up to 30
organizations, reading up to three pages (300 entries) of their public events
for newly created repositories and tagged releases: one request per quiet
organization. Without credentials, GitHub allows 60 requests an hour per public
IP address; an optional token raises it to 5,000 (see the
[main README](../README.md#optional-github-token-aim-and-tcw)).
The list is ordered on purpose, and the order is the priority: the
organizations of the lab table in `source_list.py`, in its order, then those added as
sources, in theirs. When the limit is reached, collection stops there: the last
organizations are the ones skipped, the coverage notes and the orange GitHub
chip name them. To give an organization priority, move it up; the order does not
rotate from day to day. A minimum 48-hour GitHub
lookback catches leads near the daily cutoff. GitHub API failures and collection
limits appear in the coverage notes. The public events feed may lag
or omit releases.

AIM makes one additional Codex call when priority leads need review. The review
prioritizes topical official announcements found in direct X feeds or web search.
It also takes up topical GitHub candidates and formalization-related mentions
found in the first pass's search results. It asks for primary-source verification and records
inclusions and exclusions in the private edition record. Outstanding leads are
retried for up to seven days; the coverage notes give their number, not their
addresses. The retry queue holds up to 48 leads, with up to 16 reviewed per
daily run.

## Optional Twitter/X API coverage

AIM only reads X: it never posts, likes or follows. Create an app in the
[X Developer Console](https://console.x.com/) and obtain its
Bearer Token. API access uses prepaid credits. Set a **$5 spending limit** in the
console; this is the authoritative account-wide billing safeguard.
See [access instructions](https://docs.x.com/x-api/getting-started/getting-access)
and [pricing](https://docs.x.com/x-api/getting-started/pricing).

Put the Bearer Token, copied from your app's **Keys and tokens** section, in a
private JSON file, for example `/path/to/private-data/twitter.json`:

```json
{
  "bearer_token": "YOUR_X_API_BEARER_TOKEN"
}
```

Keep the file **outside this repository and the public HTML directory**. It must
belong to the current user, be a regular file (not a symlink), and have no
group/other permissions:

```sh
chmod 600 /path/to/private-data/twitter.json
```

Enable collection in `settings.json` (a relative path is taken from the private
directory):

```json
"twitter": {"credentials": "twitter.json", "monthly_budget_cents": 500, "max_posts": 30}
```

or for one run with `--twitter-credentials`, `--twitter-monthly-budget` and
`--twitter-max-posts`. The budget is in **USD cents**: `500` means $5, `200`
means $2. The post limit is shared across accounts. Without credentials, AIM
makes no X requests. The token itself is never a command-line argument.
Initialization, source management, demos and HTML-only rebuilding make no X calls.

Enabled X sources, including legacy `Name — X : @handle` entries, are collected.
User IDs and dated posts are cached privately in `private/twitter-state.json`.
Fully collected intervals are reused, so overlapping daily windows do not reread
those posts. Replies and reposts are excluded. Requests use five-post pages,
at most three pages per account and a 60-second collection budget. Collection is
breadth first: the first page of every account, then later pages, a round at a
time, with what is left of the run's post allowance. Busy accounts thus cannot use
it up before quieter ones are read, and an empty page costs nothing. Account
priority rotates when the run budget prevents all accounts being checked. Busy accounts,
pagination caps and skipped accounts are explicitly reported as coverage gaps.
Partial intervals may be fetched again; the cache does not claim completeness.
Retained evidence covers at most 40 days / 1,500 posts per account. Historical runs
also consume the shared budget, and old timelines may not be available.

The local ledger estimates $0.005 per post and $0.010 per user lookup. It reserves
maximum request cost **before** each request and refunds unused reservations only
after a valid response. Ambiguous failures keep their reservation; this can stop
collection earlier than actual billing. There are no automatic retries. HTTP
401/402/403/429 stops further X collection in that window; other research continues.
Token values and upstream error bodies are never passed to Codex or logged.

The ledger resets at the start of each **UTC calendar month**, which can differ
from X's billing cycle. It tracks this installation only, not other apps or users,
and prices may change. Keep the console spending limit enabled, and do not delete
the state file to resume collection: deleting it loses budget accounting. If the
state file is unreadable, AIM makes no X request, publishes the edition without
X, logs an error and ends with a non-zero exit code until the file is repaired.
At current prices $5 buys roughly 1,000 post reads before user lookup costs;
30 reads/day leaves some room for lookups in a 31-day month. This bounds costs,
but does not guarantee full coverage of all configured accounts.

Run the offline tests with:

```sh
cd /absolute/path/to/watch-sites/aim && python3 -m unittest discover -s tests -v
```

`./run-tests.sh`, at the root of the repository, runs the tests of the three sites and
of their shared module.
