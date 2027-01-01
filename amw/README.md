# AMW · arXiv Math Watch

AMW monitors the daily arXiv announcements in mathematics. It ranks new
submissions and cross-listings by relevance to your keywords and puts papers by
followed authors first. It publishes a static HTML page each day, with a dated
archive.

AIM, AMW and TCW, three sister watch sites, live in [one repository](../README.md) and are
presented in [this blog post](https://djalil.chafai.net/blog/2026/12/20/aim-amw-tcw/).

![AMW edition built from the fictional example settings](docs/screenshot.png)

AMW requires Python 3.11 or later on a Unix-like system. It uses only the
standard library. It is released under the [MIT licence](../LICENSE).

## Local settings

Your watchlist stays in an owner-only private directory, outside the repository
and outside the published site. A typical web site layout is:

```text
site/
├── htdocs/amw/          public pages, served at /amw/
└── amw-private/         owner-only (0700)
    ├── settings.json    your watchlist (0600)
    └── cron.log         log of the last runs (0600)
```

[`settings.example.json`](settings.example.json) is a fictional watchlist for
logic, with invented author names.

| Key | Meaning |
| --- | --- |
| `output_dir` | Public directory for the pages. A relative path is resolved from the settings file's directory, for example `../htdocs/amw`. |
| `categories` | arXiv categories eligible for keyword scoring. Only their archives are read (`math.PR` → `math`), followed authors included. |
| `bonus_categories` | One more point for eligible papers in these categories. |
| `high_keywords`, `medium_keywords` | The two keyword priority levels. A trailing asterisk matches a word prefix. |
| `authors` | Followed authors, written “Given name Family name”: the first word is the given name, the rest the family name. The given name matches in full or abbreviated: “Ariane”, “A.”, not “Anna”; “J.-L.” for “Jean-Luc”. |
| `author_ids` | Optional. Followed authors, given by arXiv author identifier (see below). |
| `my_author_id` | Optional. Your own arXiv author identifier: marks the papers that cite you and, without keyword lists, turns on the automatic mode (see below). |

## arXiv author identifiers

A public [arXiv author identifier](https://info.arxiv.org/help/author_identifiers.html)
such as `warner_s_1` designates one person; the ORCID iD linked to an arXiv
account works too. Prefer `author_ids` to `authors` for the followed authors who
have one: at each run, AMW reads the author's name and list of papers on arXiv.
It then recognizes a paper that arXiv links to the author's account under any
spelling of the name, and otherwise matches the name as for `authors`. Many
authors have no public identifier, and `https://arxiv.org/a/IDENTIFIER` then
answers “not found”: list them by name in `authors`.

Each identifier costs one request to arXiv per run. If arXiv does not answer
for one of them, this author is skipped: the edition is published, then the
command fails and names the author.

## Papers that cite you

With `my_author_id`, your own arXiv author identifier, each selected paper that
cites one of your papers shows “citation”, or “2 citations” and so on, after its links; hover over this mark to read the titles of
your papers that it cites. The line above the papers gives how many have one; a click
there shows only these papers, a second one all of them.

At each run, AMW reads the list of your papers on arXiv, then the HTML version
of each selected paper on arXiv, with one request per paper. One of your papers
is cited when the bibliography contains its arXiv identifier, or its title in a
reference that also gives your family name (a short title can be part of
someone else's). A title counts if it has at least four consecutive words
outside formulas. arXiv
has no HTML version of some papers: they show “Citations not checked”. If
arXiv does not answer for your identifier or for a paper, the edition is
published without these marks, then the command fails.

## Automatic mode

With `my_author_id` and no keyword lists in the settings, AMW also draws the
keywords from your papers:

```json
{
  "output_dir": "../htdocs/amw",
  "categories": ["math.LO", "cs.LO"],
  "bonus_categories": ["math.LO"],
  "authors": ["Ariane Modélis", "Nils Axiomer"],
  "my_author_id": "warner_s_1"
}
```

The first run uses the titles and abstracts of all the papers that arXiv lists
for this identifier. The weight of a two-word phrase is the number of papers
that contain it. A phrase found in at least a tenth of your papers, and in at
least three, becomes a high keyword; one found in at least a twentieth, and in
at least two, a medium keyword. AMW keeps at most 20 high and 30 medium
keywords, heaviest first.

A keyword must also be specific to your work. The first run reads the 2,000
most recent papers of your `categories` with one request to the arXiv API. A
high keyword is at least 20 times more frequent in your papers than in these,
a medium keyword at least 10 times. A phrase such as “Brownian motion”,
frequent everywhere in probability, is thus left out. Common
English words, formulas, and punctuation end a phrase.

AMW writes the two lists to `settings.json`, and later runs read them there.
Edit them as you wish. To draw them again, for example after new papers, delete
both lists from the settings.

## Installation

```sh
git clone https://github.com/djalilchafai/watch-sites.git /absolute/path/to/watch-sites
install -d -m 0700 /absolute/path/to/site/amw-private
install -m 0600 /absolute/path/to/watch-sites/amw/settings.example.json /absolute/path/to/site/amw-private/settings.json
```

Edit `settings.json`, then try it in the terminal without publishing:

```sh
/usr/bin/python3 /absolute/path/to/watch-sites/amw/amw.py --config /absolute/path/to/site/amw-private/settings.json --stdout
```

## Daily publication with cron

[`amw-cron.sh`](amw-cron.sh) takes the private directory, reads its
`settings.json` and publishes to its `output_dir` with web-readable permissions.
Add the line from [`crontab.example`](crontab.example) with `crontab -e`:

```cron
0 8 * * * /absolute/path/to/watch-sites/amw/amw-cron.sh /absolute/path/to/site/amw-private >> /absolute/path/to/site/amw-private/cron.log 2>&1
```

If the web server is another machine, append your synchronization command to
the same line, for example `; unison PROFILE -batch` or `; rsync -a site/htdocs/ server:/var/www/htdocs/`.
Set `ARXIV_CONTACT_EMAIL` to give arXiv an optional contact address.

## Published editions

The site contains the latest edition (`index.html`) and a dated archive
(`archives/`). Edition dates come from the arXiv bulletin. Rerunning the same
bulletin updates its edition. A feed truncated at arXiv's limit of 2000 entries
is replaced by arXiv's listing of the day. An edition missed in the past week
(feeds late or unreadable) is published by the next run, from arXiv's listings
and API, since the feeds carry the current bulletin only. If a feed of the watched archives cannot be read, the
previous edition stays online, the command reports the failure, and a
line on the latest page says why no new edition came (weekend, holiday,
unreadable feed); the next edition removes it. Empty feeds are not
a failure: arXiv announces nothing on Saturdays, Sundays and holidays, and
rebuilds its feeds after midnight in New York, sometimes hours late.

When the sister watch sites [AIM](../aim/) or
[TCW](../tcw/) are published next to `output_dir`
(`../aim/index.html`, `../tcw/index.html`), every page links to them; otherwise
nothing is shown. ▲ lists every edition, ◀ and ▶ lead to the previous and next
one, and the search box filters the papers of the page without any request; Enter
searches every edition, by title and author, in the list of editions, and opening an
edition from there keeps the search. Above the papers, a line gives their number, with
buttons that expand or collapse every abstract. A checkbox left of each title
selects papers for **Download**, in the top bar: their PDFs, named as above, come in one
ZIP file, `AMW-YYYY-MM-DD.zip`, saved in the usual download folder of the browser. Each run, even one that publishes nothing, rebuilds the
header, style and footer of all saved pages, so that older editions follow.

Higher-scoring titles are darker and have a longer filled bar beside them.
Hover over a title or focus it with the keyboard to see its score out of 5.
It is computed from the distinct keywords found in the title, abstract and categories:

| Found | Points |
| --- | --- |
| `high_keywords` | 2 for one, 3 for two, 4 for three or more |
| `medium_keywords` | 1 for one, 2 for two or more |
| a category of `bonus_categories` | 1 |

The score is the sum, at most 5. A paper is selected from 3, or at any score if an
author is followed; followed authors come first, then the highest scores.

With `my_author_id`, a paper that cites you says so after its links.
As in AIM, a click on a paper opens or closes its abstract, and the mouse resting
on it shows the abstract over the page, without moving anything. **arXiv** opens the
arXiv record, **HTML** the full text in HTML, and **PDF** downloads the file
from arXiv, named `Family names - Title - arXiv_ID.pdf`. MathJax, loaded from jsDelivr, renders
TeX formulas in titles and abstracts.

## Tests

```sh
cd /absolute/path/to/watch-sites/amw && python3 -m unittest discover -s tests
```

`./run-tests.sh`, at the root of the repository, runs the tests of the three sites and
of their shared module.
