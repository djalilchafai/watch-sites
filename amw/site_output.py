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

HERE = Path(__file__).parent
STYLE = watch_common.STYLE + (HERE / "page.css").read_text(encoding="utf-8")
# In the header, which every run rebuilds in every page: search, clicks, Download.
PAGE_SCRIPT = (HERE / "page.js").read_text(encoding="utf-8").strip()
# At the end of a page, written once with it: one abstract, one PDF.
PAPER_SCRIPT = "\n" + (HERE / "paper.js").read_text(encoding="utf-8")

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
    scores = ' · scores are computed using your keywords' if count else ''
    controls = ('<div class="controls" data-panel-controls hidden>'
                '<button type="button" data-open="true">Expand all</button>'
                '<button type="button" data-open="false">Collapse all</button></div>') if count else '<div></div>'
    return ('<main>\n<div class="section-header">'
            f'<h2>{count} paper{"" if count == 1 else "s"}{citing}{scores}</h2>'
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
            + "".join(links) + "</span></div>\n<script>" + PAGE_SCRIPT + "\n" + watch_common.COMMON_SCRIPT + "</script>")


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
