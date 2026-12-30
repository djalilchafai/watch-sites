# Watch sites: AIM, AMW and TCW

Three small sister programs that each publish a static web page every day, with a
dated archive. They are presented in
[this blog post](https://djalil.chafai.net/blog/2026/12/20/aim-amw-tcw/).

| Site | What it watches | Needs |
| --- | --- | --- |
| [AIM · AI & Maths Watch](aim/) | research news on AI for mathematics, researched and summarized by the Codex CLI | Linux, Codex CLI, bubblewrap; optional: Chromium |
| [AMW · arXiv Math Watch](amw/) | the daily arXiv announcements in mathematics, ranked by your keywords and authors | — |
| [TCW · Tau Ceti Watch](tcw/) | the Tau Ceti Lean library and the roadmaps you follow | `git` |

All three require Python 3.11 or later and use only its standard library. They are
independent of the sources they watch and released under the [MIT licence](LICENSE).

## Layout

```text
watch-sites/
├── watch_common.css  their common style: colours, top bar, cards
├── preview.js        the preview of a card under the mouse
├── reload.js         a page left open reloads when a new edition is out
├── watch_common.py   what the three sites share: links between them, embedded icon,
│                     English dates, source link, safe page writes
├── run-tests.sh      every test, offline
├── aim/  amw/  tcw/  one directory per site: program, style and scripts of its pages,
│                     cron script, README, tests
```

The last line of each page gives its generation time and the last commit of the code that
made it, for example `Code bb45fd3, 28 Dec 2026`; `modified` is added when the files in use
differ from that commit. Saved editions keep their own.

Each site keeps its settings in an owner-only private directory, outside the
repository and outside the published pages, for example:

```text
site/
├── htdocs/aim/  htdocs/amw/  htdocs/tcw/   public pages
└── aim-private/ amw-private/ tcw-private/  settings.json (0600), logs
```

When two or more sites are published side by side like this, each page links to
the others; nothing is shown otherwise.

## Installation

```sh
git clone https://github.com/djalilchafai/watch-sites.git /absolute/path/to/watch-sites
```

Then follow the README of each site you want: [AIM](aim/README.md),
[AMW](amw/README.md), [TCW](tcw/README.md). Each one has a cron script,
`aim/aim-cron.sh`, `amw/amw-cron.sh` or `tcw/tcw-cron.sh`, that takes its private
directory.

### Optional GitHub token (AIM and TCW)

AIM and TCW read GitHub's public API without credentials. GitHub then allows 60
requests an hour per public IP address, shared by every machine behind it, so
another program at home can use up the allowance before the cron runs. A token
raises the limit to 5,000 an hour. Create a fine-grained personal access token
with access to public repositories only and no permission (read-only), then
either export it as `GITHUB_TOKEN` or save it alone in an owner-only file:

```sh
mkdir -p ~/.config/watch-sites
(umask 077; cat > ~/.config/watch-sites/github-token)   # paste, Enter, Ctrl-D
```

The token is sent only to `api.github.com`, not on redirects, and never to the
research engine's sandbox. A file readable by others is ignored with a warning.

## Tests

```sh
/absolute/path/to/watch-sites/run-tests.sh
```

The tests use neither the network nor any paid service.

## History

AIM, AMW and TCW began as three repositories, merged here with their history in
December 2026: [aim](https://github.com/djalilchafai/aim),
[amw](https://github.com/djalilchafai/amw), [tcw](https://github.com/djalilchafai/tcw),
now archived.
