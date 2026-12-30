"""HTML publishing and archives for arXiv Math Watch."""

import datetime as dt
import fcntl
import html
import os
import sys
from pathlib import Path
import re
from urllib.parse import quote
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from pdf_names import pdf_filename

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from watch_common import atomic_write, english_date, generated_now, icon, source_link  # noqa: E402
import watch_common  # noqa: E402


def today():
    """Today's date at arXiv (New York)."""
    return dt.datetime.now(ZoneInfo("America/New_York")).date()


FAVICON, FAVICON_LINK = icon("amw")

STYLE = watch_common.STYLE + """body { max-width: 1238px; margin: auto; padding: 0 24px 2rem; font: 1rem/1.5 system-ui, sans-serif; }
/* The line is as wide as the text, as in AIM and TCW. */
header { border-bottom: 1px solid var(--rule); }
header > nav { min-height: 56px; flex-wrap: nowrap; }
header h1, .edition-date { white-space: nowrap; }
nav { display: flex; align-items: center; gap: 12px; }
.edition-date { color: var(--muted); font-size: 13px; }
@media (max-width: 820px) {
    header > nav { flex-wrap: wrap; padding-bottom: .5rem; }
    .site-tools { order: 2; flex-basis: 100%; }
}
/* On phones: the name and the sister sites, then the date, search and arrows. */
@media (max-width: 480px) {
    body { padding-inline: 12px; }
    header h1 { font-size: 14px; }
    header > nav::after { content: ""; order: 2; flex-basis: 100%; height: 0; }
    .edition-date { order: 3; }
    .site-tools { order: 4; flex: 1 1 0; min-width: 0; }
}
h1, h2, h3 { font-family: Georgia, serif; line-height: 1.2; }
h1 { font: 700 16px/1.2 system-ui, sans-serif; margin: 0; }
h1 a { color: inherit; text-decoration: none; }
h1 a:hover { text-decoration: underline; }
h2 { font-size: 1.55rem; margin: .7em 0 .6em; }
h3[data-score] { display: grid; grid-template-columns: 2.4rem minmax(0, 1fr);
                 justify-items: start; gap: .55rem; }
h3[data-score]::before {
    content: ""; width: 100%; height: .5rem; margin-block-start: .42em; border-radius: .15rem;
    background: linear-gradient(to right, currentColor var(--score-fill),
                                #dedbd2 var(--score-fill));
}
h3[data-score="0"] { --score-fill: 0%; color: #707070; }
h3[data-score="1"] { --score-fill: 20%; color: #686868; }
h3[data-score="2"] { --score-fill: 40%; color: #606060; }
h3[data-score="3"] { --score-fill: 60%; color: #575757; }
h3[data-score="4"] { --score-fill: 80%; color: #292929; }
h3[data-score="5"] { --score-fill: 100%; color: #000000; }
.paper-title { position: relative; display: inline-block; }
.paper-score { position: absolute; z-index: 1; inset-block-end: 100%; inset-inline-start: 0;
               visibility: hidden; width: max-content; padding: .2rem .45rem;
               border: 1px solid var(--line-strong); border-radius: .3rem;
               background: var(--paper); font: .9rem system-ui, sans-serif; }
.paper-title:hover .paper-score, .paper-title:focus-visible .paper-score { visibility: visible; }
a { color: var(--accent); text-underline-offset: .17em; }
a:focus-visible, button:focus-visible, .paper-title:focus-visible {
    outline: 2px solid currentColor; outline-offset: 3px;
}
/* A paper is a card, as an entry of AIM: a click opens it, and the chevron says so. Title,
   then authors, categories, links and citations on one line, then the abstract. */
article { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 12px; position: relative;
          margin-bottom: 7px; padding: 11px 50px 11px 42px; overflow-wrap: anywhere; font-size: 13px; line-height: 1.7; cursor: pointer; }
article h3 { flex-basis: 100%; margin: 0; }
article p { margin: 0; color: var(--muted); font-weight: 650; }
.paper-links { display: contents; }
.paper-links .meta { order: 1; }
.paper-links a { order: 2; }
.paper-links [role="status"] { order: 3; }
/* A dot between authors, categories, links and citations. */
article h3 + p::after, .paper-links span.meta::after { content: "·"; margin-left: 8px; font-weight: normal; }
article h3 + p, .paper-links span.meta { margin-right: -4px; }
.paper-links .citation::before { content: "·"; margin-right: 8px; color: var(--muted); font-weight: normal; }
.paper-links .citation { margin-left: -4px; }
article p.abstract { order: 4; flex-basis: 100%; margin: 9px 0 6px; padding-top: 13px; border-top: 1px solid var(--line);
                     color: inherit; font-size: 15px; font-weight: normal; cursor: auto; }
.summary-toggle { padding: 0; border: 0; background: none; }
mjx-container[display="true"] { overflow-x: auto; overflow-y: hidden; }
.meta { color: var(--muted); font-size: 13px; }
footer { margin-top: 1rem; padding-top: .6rem; border-top: 1px solid var(--line); color: var(--muted); font-size: 12px; }
footer p { margin: 0; }
.intro { margin: 14px 0 4px; }
/* Why no new edition came today, on the latest page until the next edition. */
.notice { margin: 8px 0; padding: 6px 10px; border-left: 3px solid var(--line-strong); background: var(--paper);
          color: var(--muted); font-size: 13.5px; line-height: 1.5; }
/* The line above the papers, as in AIM: their number, and buttons for the papers. */
.section-header { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px; margin: 10px 0 8px; }
.section-header h2 { flex: 1; margin: 0; white-space: nowrap; font: 400 13px/1.4 system-ui, sans-serif; color: var(--muted); }
/* The papers that cite the watched author: their mark, and the button that shows only them. */
.paper-links .citation, .cited-only { color: var(--accent); }
.paper-links .citation { order: 3; }  /* after the links */
.cited-only { padding: 1px 6px; border: 0; border-radius: 5px; background: none; font: inherit; text-decoration: underline;
              text-underline-offset: .17em; cursor: pointer; }
.cited-only:hover, .cited-only[aria-pressed="true"] { background: var(--tint-hover); }
.cited-only[aria-pressed="true"]::after { content: " ×"; }
/* A checkbox per paper, in a column left of the score bar, for the Download button. */
input.pick { position: absolute; left: 15px; top: 16px; width: 16px; height: 16px; margin: 0;
             accent-color: var(--accent); cursor: pointer; border-radius: 3px; }
/* Download, in the top bar so that it stays in view, and what it is doing, just under it. */
.download { position: relative; height: 32px; }
.download button { width: 104px; height: 32px; padding: 0; border: 1px solid var(--line-strong); border-radius: 5px;
                   background: var(--tint); color: var(--accent); font: 14px/1 system-ui, sans-serif; cursor: pointer; }
.download button:hover { background: var(--tint-hover); }
.download button:disabled { border-color: var(--line); background: transparent; color: var(--muted); cursor: default; }
.download-status:not(:empty) { position: absolute; top: calc(100% + 6px); right: 0; padding: 4px 10px;
                               border: 1px solid var(--line-strong); border-radius: 5px; background: var(--surface);
                               box-shadow: 0 4px 16px #29554b33; font-size: 13px; white-space: nowrap; }
/* Room for it: a shorter search, and where the bar is tight a small button, only once a paper is checked. */
@media (min-width: 821px) { .site-search input { width: clamp(120px, calc(100vw - 816px), 260px); } }
@media (max-width: 480px), (min-width: 821px) and (max-width: 930px) {
    .site-tools { gap: 6px; }
    .download button { width: 44px; }
    .download button:disabled, .download-word { display: none; }
    .download button::before { content: "▼ "; font-size: 11px; }
    .download-status:not(:empty) { right: -132px; } /* up to the end of the bar */
}
"""

MATHJAX = """<script>
window.MathJax = {
    loader: {load: ["ui/safe"]},
    tex: {inlineMath: {"[+]": [["$", "$"]]}},
    startup: {elements: [".paper-title", ".abstract"]},
    options: {
        safeOptions: {allow: {URLs: "none", classes: "none", cssIDs: "none", styles: "none"}}
    }
};
</script>
<script defer src="https://cdn.jsdelivr.net/npm/mathjax@4.1.3/tex-chtml.js"></script>
"""

PAPER_SCRIPT = """
document.addEventListener("click", async (event) => {
    const toggle = event.target.closest("button.summary-toggle");
    if (toggle) {
        const abstract = document.getElementById(toggle.getAttribute("aria-controls"));
        abstract.hidden = !abstract.hidden;
        toggle.setAttribute("aria-expanded", String(!abstract.hidden));
        return;
    }

    const link = event.target.closest("a[data-filename]");
    if (!link || event.defaultPrevented || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey || event.button !== 0) return;

    event.preventDefault();
    if (link.getAttribute("aria-busy") === "true") return;
    const status = link.parentElement.querySelector("[role=status]");
    link.setAttribute("aria-busy", "true");
    status.textContent = "Preparing the PDF…";
    try {
        const response = await fetch(link.href, {credentials: "omit"});
        if (!response.ok || !response.headers.get("content-type")?.startsWith("application/pdf")) {
            throw new Error("PDF unavailable");
        }
        const url = URL.createObjectURL(await response.blob());
        const download = document.createElement("a");
        download.href = url;
        download.download = link.dataset.filename;
        document.body.append(download);
        download.click();
        download.remove();
        setTimeout(() => URL.revokeObjectURL(url), 60_000);
        status.textContent = "";
    } catch {
        status.textContent = "Download unavailable. ";
        const direct = document.createElement("a");
        direct.href = link.href;
        direct.textContent = "Open the PDF on arXiv";
        status.append(direct);
    } finally {
        link.removeAttribute("aria-busy");
    }
});
"""


def watch_sites(output_dir, prefix):
    return watch_common.watch_sites(output_dir, "amw", prefix)


def saved_days(output_dir):
    """The dates of the saved editions, latest first."""
    return sorted((path.stem for path in (output_dir / "archives").glob("*.html")
                   if re.fullmatch(r"\d{4}-\d{2}-\d{2}", path.stem)), reverse=True)


def header(output_dir, days, day=None, latest=False):
    """The header of the latest page (latest), of an archived edition (day) or of the listing.

    It depends only on the saved editions and the sister sites: every run rebuilds it
    in every page, so that old archives follow the current layout and neighbours."""
    if latest:
        home, prefix = "./", "../"
        tools = site_tools("archives/", previous=days[1] if len(days) > 1 else None, prefix="archives/")
    elif day:
        home, prefix = "../", "../../"
        index = days.index(day)
        tools = site_tools("./", previous=days[index + 1] if index + 1 < len(days) else None,
                           following=days[index - 1] if index > 0 else None)
    else:
        home, prefix = "../", "../../"
        tools = site_tools(None)
    date = (f'<time class="edition-date" datetime="{day}">{english_date(day)}</time>\n'
            if day else "")
    return f"""<header>
<nav aria-label="Navigation">
<h1><a href="{home}">arXiv Math Watch</a></h1>
{date}{tools}
{watch_sites(output_dir, prefix)}
</nav>
</header>"""


ABOUT = ("<strong>Automated selection of new arXiv papers, not reviewed.</strong> "
         "Thank you to arXiv for use of its open access interoperability.")
GENERATED = re.compile(r"<footer>.*? · Generated on ([^<]*)</p>", re.S)


# The line under the header, as in AIM and TCW.
INTRO = ('<p class="intro">Automatic daily selection of new arXiv papers in mathematics, ranked by '
         'keywords and authors, with links to abstracts, full texts and PDFs.</p>')


def footer(generated=None):
    """What the site is; its source code and when the page was generated (if known),
    as in AIM and TCW. Rebuilding an old page keeps its own generation time."""
    stamp = f" · Generated on {generated}" if generated else ""
    return (f'<footer><p>{ABOUT}</p><p>{source_link("amw")}{stamp}</p></footer>')


PAPER_TITLE = re.compile(r'<span class="paper-title"[^>]*>(.*?)<span class="paper-score"', re.S)
PAPER_AUTHORS = re.compile(r'</h3>\n<p>(.*?)</p>', re.S)


def listing(output_dir, days, generated):
    """archives/index.html: every edition, with the titles and authors of its papers,
    read in its saved page, for the search across editions."""
    items = []
    for day in days:
        text = (output_dir / "archives" / f"{day}.html").read_text(encoding="utf-8")
        words = " ".join(PAPER_TITLE.findall(text) + PAPER_AUTHORS.findall(text))
        words = html.escape(html.unescape(re.sub(r"<[^>]+>", " ", words)), quote=True)
        items.append(f'<li data-search="{words}"><a href="{day}.html">{english_date(day)}</a></li>')
    return page("Archives", header(output_dir, days), "<ul>" + "\n".join(items) + "</ul>",
                heading="Archives", generated=generated)


# The mark of a paper that cites the author (before 2026-12-20: "Cites Name (n)"; until 2026-12-30: "Citation").
CITATION = re.compile(r'<strong class="meta(?: citation)?" title="([^"]*)">(?:[Cc]itation|\d+ citations|Cites .*? \(\d+\))</strong>', re.S)


def citation_mark(titles):
    """The mark of a paper that cites the user: how many papers, with their titles (escaped, one a line) on hover."""
    count = titles.count("\n") + 1
    return f'<strong class="meta citation" title="{titles}">{"citation" if count == 1 else f"{count} citations"}</strong>'


SECTION = re.compile(r'<main>\n(?:<div class="section-header">.*?</div></div>\n)?', re.S)


def section_header(text):
    """The line above the papers of an edition, counted in its page, with the papers
    that cite the watched author, if any."""
    count = text.count('<article')
    citing = len(CITATION.findall(text))
    citing = (' · <button type="button" class="cited-only" aria-pressed="false" title="Shows only these papers, or all again">'
              f'{citing} with a citation</button>') if citing else ''
    controls = ('<div class="controls" data-panel-controls hidden>'
                '<button type="button" data-open="true">Expand all</button>'
                '<button type="button" data-open="false">Collapse all</button></div>') if count else '<div></div>'
    return ('<main>\n<div class="section-header">'
            f'<h2>{count} paper{"" if count == 1 else "s"}{citing}</h2>'
            + controls + '</div>\n')


def refresh_pages(output_dir):
    """Rebuild the tab title and icon, style, header and footer of every saved page; the rest is left untouched."""
    days = saved_days(output_dir)
    pages = [(output_dir / "index.html", {"day": days[0] if days else None, "latest": True}),
             (output_dir / "archives" / "index.html", {})]
    pages += [(output_dir / "archives" / f"{day}.html", {"day": day}) for day in days]
    for path, options in pages:
        if not path.is_file() or (options.get("latest") and not days):
            continue
        text = path.read_text(encoding="utf-8")
        if path.name == "index.html" and path.parent.name == "archives":
            generated = GENERATED.search(text)
            updated = listing(output_dir, days, generated and generated[1])
            if updated != text:
                write_page(path, updated)
            continue
        updated = re.sub(r"<style>.*?</style>", lambda _: f"<style>{STYLE}</style>", text, count=1, flags=re.S)
        if options.get("day"):
            updated = watch_common.refresh_head(updated, "amw", english_date(options["day"]))
        updated = re.sub(r'<header>.*?</header>\n(?:<p class="intro">.*?</p>\n)?',
                         lambda _: header(output_dir, days, **options) + "\n" + INTRO + "\n",
                         updated, count=1, flags=re.S)
        if options.get("day"):
            updated = SECTION.sub(lambda _: section_header(text), updated, count=1)
            updated = updated.replace(">Fiche</a>", ">arXiv</a>")  # until 2026-12-29
            updated = CITATION.sub(lambda mark: citation_mark(mark[1]), updated)
        generated = GENERATED.search(text)
        updated = re.sub(r"</main>\n(?:<footer>.*?</footer>\n)?",
                         lambda _: f"</main>\n{footer(generated and generated[1])}\n",
                         updated, count=1, flags=re.S)
        if updated != text:
            write_page(path, updated)


def page(title, top, body, has_papers=False, heading="", generated=None):
    """title: the date of the edition (YYYY-MM-DD), or the name of the page."""
    detail = english_date(title) if re.fullmatch(r"\d{4}-\d\d-\d\d", title) else title
    script = f"<script>{PAPER_SCRIPT}</script>" if has_papers else ""
    mathjax = MATHJAX if has_papers else ""
    main_heading = f"<h2>{heading}</h2>\n" if heading else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{FAVICON_LINK}
<title>{watch_common.page_title("amw", detail)}</title>
<style>{STYLE}</style>
{mathjax}</head>
<body>
{top}
{INTRO}
<main>
{main_heading}{body}
</main>
{footer(generated)}
{script}
</body>
</html>
"""


def paper_html(paper):
    arxiv_id = quote(paper["id"], safe="/")
    title = html.escape(paper["title"])
    authors = html.escape(paper["authors"])
    categories = html.escape(paper["categories"])
    summary = html.escape(paper["summary"])
    filename = html.escape(pdf_filename(paper["author_names"], paper["title"], paper["id"]))
    cites = ""
    if paper.get("cites", []) is None:
        cites = '\n<span class="meta">Citations not checked</span>'
    elif paper.get("cites"):
        cited = html.escape("\n".join(paper["cites"]))
        cites = "\n" + citation_mark(cited)
    score = f'{paper["score"]}/5'
    if paper["score"] >= 4:
        score = f"<strong>{score}</strong>"
    return f"""<article lang="en">
<h3 data-score="{paper["score"]}"><span class="paper-title" tabindex="0" aria-describedby="score-{arxiv_id}">{title}<span class="paper-score" id="score-{arxiv_id}" role="tooltip">{score}</span></span></h3>
<p>{authors}</p>
<div class="paper-links">
<button type="button" class="summary-toggle" aria-controls="abstract-{arxiv_id}" aria-expanded="false">Abstract</button>
<a href="https://arxiv.org/pdf/{arxiv_id}" data-filename="{filename}">PDF</a>
<a href="https://arxiv.org/html/{arxiv_id}">HTML</a>
<a href="https://arxiv.org/abs/{arxiv_id}">arXiv</a>
<span class="meta">{categories}</span>{cites}
<span role="status"></span>
</div>
<p class="abstract" id="abstract-{arxiv_id}" hidden>{summary}</p>
</article>"""


def site_tools(up, previous=None, following=None, prefix=""):
    """Search, download, all editions (up, None on the listing itself), previous and next edition.

    The search filters the papers of the page, or the dates of the listing, without any
    request; the script lives in the header, which every run rebuilds in every page."""
    if up is None:  # greyed arrows keep every button in place
        links = ['<span class="nav-arrow" aria-current="page" title="All editions">▲</span>']
    else:
        links = [f'<a class="nav-arrow" href="{up}" aria-label="All editions" title="All editions">▲</a>']
    for neighbor, label, triangle, relation in ((previous, "Previous edition", "◀", "prev"),
                                                (following, "Next edition", "▶", "next")):
        if neighbor:
            links.append(f'<a class="nav-arrow" href="{prefix}{neighbor}.html" rel="{relation}" '
                         f'aria-label="{label}" title="{label}">{triangle}</a>')
        else:
            links.append(f'<span class="nav-arrow" aria-disabled="true" '
                         f'aria-label="{label} unavailable" title="{label} unavailable">'
                         f'{triangle}</span>')
    every = (f' data-all="{up}" title="Filters this page; Enter searches every edition"' if up
             else ' title="Searches every edition, by title and author"')
    download = ('<span class="download"><button type="button" data-download disabled aria-label="Download the checked papers" '
                'title="Check papers to download their PDFs in one ZIP file"><span class="download-word">Download</span> '
                '<span class="download-count"></span></button>'
                '<span class="download-status" role="status"></span></span>') if up else ""
    return (f'<div class="site-tools"><div class="site-search"{every} hidden>'
            '<input type="search" aria-label="Find in this page" placeholder="Title, author or keyword…">'
            f'</div>{download}<span class="edition-pager" role="group" aria-label="Browse editions">'
            + "".join(links) + "</span></div>\n<script>" + SEARCH_SCRIPT + "\n" + watch_common.PREVIEW_SCRIPT + "</script>")


SEARCH_SCRIPT = """(() => {
  // Typing filters this page (papers, or editions in the listing, whose data-search
  // holds their titles and authors); Enter opens the listing filtered the same way;
  // ?q= in the address applies a search on arrival, and the listing passes it on.
  const box = document.querySelector('.site-search'), input = box.querySelector('input');
  const fold = text => text.normalize('NFD').replace(/\\p{M}/gu, '').toLowerCase();
  let citedOnly = false;
  const filter = () => {
    const terms = fold(input.value).split(/\\s+/).filter(Boolean);
    const query = input.value.trim() ? '?q=' + encodeURIComponent(input.value.trim()) : '';
    for (const item of document.querySelectorAll('main > article, main li')) {
      const text = fold((item.dataset.search || '') + ' ' + item.textContent);
      item.hidden = !terms.every(term => text.includes(term))
        || (citedOnly && item.matches('article') && !item.querySelector('.citation'));
      const link = item.dataset.search !== undefined && item.querySelector('a');
      if (link) link.search = query;
    }
  };
  box.hidden = false;
  input.addEventListener('input', filter);
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' && box.dataset.all && input.value.trim())
      location.href = box.dataset.all + '?q=' + encodeURIComponent(input.value.trim());
  });
  // "n with a citation" keeps only those papers; a second click shows them all.
  document.addEventListener('click', event => {
    const button = event.target.closest('.cited-only');
    if (!button) return;
    citedOnly = !citedOnly;
    button.setAttribute('aria-pressed', String(citedOnly));
    filter();
  });
  // A click anywhere on a paper presses its chevron, except on a link or a control, in the
  // abstract itself, or at the end of a selection of text.
  document.addEventListener('click', event => {
    const paper = event.target.closest('main > article');
    if (paper && !event.target.closest('a, button, input, .abstract') && !String(getSelection()))
      paper.querySelector('button.summary-toggle')?.click();
  });
  // Expand all / Collapse all: every abstract of the page.
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-panel-controls] button[data-open]');
    if (!button) return;
    for (const toggle of document.querySelectorAll('button.summary-toggle')) {
      const abstract = document.getElementById(toggle.getAttribute('aria-controls'));
      if (!abstract) continue;
      abstract.hidden = button.dataset.open !== 'true';
      toggle.setAttribute('aria-expanded', String(!abstract.hidden));
    }
  });
  document.addEventListener('DOMContentLoaded', () => {
    const controls = document.querySelector('[data-panel-controls]');
    if (controls) controls.hidden = false;
    for (const article of document.querySelectorAll('main > article')) {
      const title = article.querySelector('.paper-title');
      if (!article.querySelector('a[data-filename]') || !title) continue;
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.className = 'pick';
      box.setAttribute('aria-label', 'Select for download: ' + title.firstChild.textContent);
      article.prepend(box);
    }
  });
  // Download: the PDFs of the checked papers, named as by the PDF link, in
  // one ZIP file (stored, not compressed: PDFs already are), in every browser.
  const button = () => document.querySelector('[data-download]');
  const checked = () => [...document.querySelectorAll('input.pick:checked')];
  const count = () => {
    const n = checked().length;
    button().disabled = !n;
    document.querySelector('.download-count').textContent = n || '';
  };
  document.addEventListener('change', event => { if (event.target.matches('input.pick')) count(); });
  const table = Array.from({length: 256}, (_, n) => {
    for (let k = 0; k < 8; k++) n = n & 1 ? 0xEDB88320 ^ (n >>> 1) : n >>> 1;
    return n >>> 0;
  });
  const crc32 = bytes => {
    let c = 0xFFFFFFFF;
    for (const b of bytes) c = table[(c ^ b) & 255] ^ (c >>> 8);
    return (c ^ 0xFFFFFFFF) >>> 0;
  };
  const zip = files => {
    const now = new Date(), parts = [], central = [];
    const time = now.getHours() << 11 | now.getMinutes() << 5 | now.getSeconds() >> 1;
    const day = (now.getFullYear() - 1980) << 9 | (now.getMonth() + 1) << 5 | now.getDate();
    let offset = 0;
    for (const {name, bytes} of files) {
      const path = new TextEncoder().encode(name), crc = crc32(bytes);
      const local = new DataView(new ArrayBuffer(30)), entry = new DataView(new ArrayBuffer(46));
      local.setUint32(0, 0x04034b50, true);
      entry.setUint32(0, 0x02014b50, true);
      entry.setUint16(4, 20, true);
      for (const [view, at] of [[local, 4], [entry, 6]]) {
        view.setUint16(at, 20, true);           // version needed
        view.setUint16(at + 2, 0x0800, true);   // names in UTF-8
        view.setUint16(at + 6, time, true);
        view.setUint16(at + 8, day, true);
        view.setUint32(at + 10, crc, true);
        view.setUint32(at + 14, bytes.length, true);
        view.setUint32(at + 18, bytes.length, true);
        view.setUint16(at + 22, path.length, true);
      }
      entry.setUint32(42, offset, true);
      parts.push(local, path, bytes);
      central.push(entry, path);
      offset += 30 + path.length + bytes.length;
    }
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, files.length, true);
    end.setUint16(10, files.length, true);
    end.setUint32(12, central.reduce((n, part) => n + part.byteLength, 0), true);
    end.setUint32(16, offset, true);
    return new Blob([...parts, ...central, end], {type: 'application/zip'});
  };
  document.addEventListener('click', async event => {
    if (!event.target.closest('[data-download]') || button().disabled) return;
    const status = document.querySelector('.download-status'), boxes = checked(), files = [];
    const date = document.querySelector('.edition-date')?.getAttribute('datetime') || 'papers';
    const name = 'AMW-' + date + '.zip';
    let failed = 0;
    button().disabled = true;
    for (const box of boxes) {
      const link = box.closest('article').querySelector('a[data-filename]');
      status.textContent = 'Downloading ' + (files.length + failed + 1) + ' of ' + boxes.length + '…';
      try {
        const response = await fetch(link.href, {credentials: 'omit'});
        if (!response.ok || !response.headers.get('content-type')?.startsWith('application/pdf')) throw 0;
        files.push({name: link.dataset.filename, bytes: new Uint8Array(await response.arrayBuffer())});
        box.checked = false;
      } catch {
        failed++;
      }
    }
    if (files.length) {
      const url = URL.createObjectURL(zip(files)), save = document.createElement('a');
      save.href = url;
      save.download = name;
      document.body.append(save);
      save.click();
      save.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    }
    status.textContent = (files.length ? files.length + ' in ' + name : 'Nothing saved')
      + (failed ? ', ' + failed + ' unavailable' : '') + '.';
    setTimeout(() => { status.textContent = ''; }, 10000);
    count();
  });
  const query = new URLSearchParams(location.search).get('q');
  if (query) document.addEventListener('DOMContentLoaded', () => { input.value = query; filter(); });
})();"""


NOTICE = re.compile(r'<p class="notice"[^>]*>.*?</p>\n', re.S)


def set_notice(output_dir, reason):
    """Say on the latest page why no new edition came today (reason), or remove the
    notice (reason None). A new edition replaces the page, and the notice with it."""
    path = output_dir / "index.html"
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    updated = NOTICE.sub("", text)
    if reason:
        now = dt.datetime.now().astimezone()
        line = (f"No new edition on {english_date(now.date().isoformat())} "
                f"(checked at {now:%H:%M %Z}): {reason}")
        updated = updated.replace("\n<main>\n", f'\n<p class="notice" role="status">'
                                  f'{html.escape(line, quote=False)}</p>\n<main>\n', 1)
    if updated != text:
        write_page(path, updated)


def write_page(path, content):
    atomic_write(path, content, 0o644)


def save_edition(output_dir, day, papers):
    """Write the page of an edition, the list of editions, and the latest page."""
    archives = output_dir / "archives"
    archives.mkdir(exist_ok=True)
    days = sorted({day, *saved_days(output_dir)}, reverse=True)
    body = "\n".join(map(paper_html, papers)) or "<p>No papers selected for this edition.</p>"
    generated = generated_now()

    def edition(**options):
        return page(day, header(output_dir, days, day=day, **options), body,
                    has_papers=bool(papers), generated=generated)

    write_page(archives / f"{day}.html", edition())
    write_page(archives / "index.html", listing(output_dir, days, generated))
    if day == days[0]:
        write_page(output_dir / "index.html", edition(latest=True))
    # The neighbouring editions gain their link to this one.
    refresh_pages(output_dir)


def missing_days(output_dir):
    """The weekdays of the past week without a saved edition, since the first one saved.

    These editions were missed (feed late, unreadable or truncated), unless arXiv
    announced nothing on that day (holiday).
    """
    days = saved_days(output_dir)
    past_week = [today() - dt.timedelta(days=n) for n in range(7, 0, -1)]
    return [day.isoformat() for day in past_week
            if days and day.weekday() < 5 and day.isoformat() > days[-1] and day.isoformat() not in days]


def catch_up(output_dir, fetch_missed, select_papers):
    """Publish the editions missed in the past week. Return the problem met, if any."""
    missing = missing_days(output_dir)
    if not missing:
        return None
    try:
        editions = fetch_missed(missing)
        for day in sorted(editions):
            papers = select_papers(editions[day])
            save_edition(output_dir, day, papers)
            print(f"Published the missed {day} edition to {output_dir} ({len(papers)} papers).")
    except (RuntimeError, OSError, ET.ParseError) as error:
        return f"missed editions ({', '.join(missing)}) not read: {error}"
    return None


def publish(output_dir, fetch_entries, select_papers, fetch_missed):
    output_dir.mkdir(parents=True, exist_ok=True)
    directory = os.open(output_dir, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("another AMW publication is in progress") from error
        # Saved pages follow the layout and the sister sites even when no edition is published.
        refresh_pages(output_dir)
        problem = catch_up(output_dir, fetch_missed, select_papers)
        publish_current(output_dir, fetch_entries, select_papers)
        if problem:
            raise RuntimeError(problem)
    finally:
        os.close(directory)


def publish_current(output_dir, fetch_entries, select_papers):
    """Publish the edition held by arXiv's feeds, or say on the latest page why there is none."""
    entries, failed = fetch_entries()
    if failed:
        set_notice(output_dir, "arXiv's feeds could not be read in full: " + "; ".join(failed)
                   + ". The edition was withheld rather than published incomplete; "
                   "the latest edition is shown below.")
        raise RuntimeError(f"edition not published due to incomplete feeds: {'; '.join(failed)}")

    atom = "{http://www.w3.org/2005/Atom}"
    dated_entries = [(entry.findtext(f"{atom}published", "")[:10], entry) for entry in entries]
    dates = [date for date, _ in dated_entries if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date)]
    if not dates:
        # arXiv announces nothing on Saturdays, Sundays and holidays (New York time). On
        # other days its feeds are late: the next run publishes the missed edition.
        if today().weekday() < 5:
            set_notice(output_dir, "arXiv's feeds hold no announcement (arXiv holiday, or feeds "
                       "late: the edition will then be added by the next update). "
                       "The latest edition is shown below.")
            print("No dated edition found in the arXiv feeds (arXiv holiday, or feeds late: "
                  "the next run will catch up).")
            return
        set_notice(output_dir, "arXiv makes no announcements on Saturdays and Sundays. "
                   "The latest edition is shown below.")
        print("No dated edition found in the arXiv feeds (weekend).")
        return
    day = dt.date.fromisoformat(max(dates)).isoformat()

    days = saved_days(output_dir)
    if days and day < days[0]:
        set_notice(output_dir, f"arXiv's feeds still hold an older edition ({day}). "
                   "The latest edition is shown below.")
        print(f"The received edition ({day}) is older than the latest archive ({days[0]}).")
        return

    papers = select_papers(entry for date, entry in dated_entries if date == day)
    save_edition(output_dir, day, papers)
    print(f"Published the {day} edition to {output_dir} ({len(papers)} papers).")
