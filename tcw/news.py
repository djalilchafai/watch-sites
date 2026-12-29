"""What changed since the previous edition: a line at the top of the page.

Both editions are read the same way, in their HTML, so that nothing else need be saved."""

from datetime import date, timedelta
from html import escape, unescape
import re

from watch_common import english_date

NAMED = 3  # new roadmaps named in the line; the others are counted


def text(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def roadmap_facts(row):
    """The layers, last report, library pull requests and own pull requests of a followed roadmap."""
    library = re.search(r"<strong>Library PRs</strong> ([\d,]+)", row)
    report = re.search(r'· report <time datetime="([^"]+)"', row)
    return {"layers": {text(name): state for state, name in
                       re.findall(r'<li class="\w+" title="(\w+)">(.*?)</li>', row, re.S)},
            "report": report[1] if report else "",
            "library": int(library[1].replace(",", "")) if library else 0,
            "pulls": {number: state for state, group in
                      re.findall(r'<span class="pr-state">(.*?)</span>(.*?)</span>', row, re.S)
                      for number in re.findall(r">#(\d+)</a>", group)}}


def facts(page):
    """The followed roadmaps by title, and the links of the merged and waiting ones (None if not shown)."""
    rows = re.findall(r'<article class="roadmap-row">(.*?)</article>', page, re.S)
    recent = re.search(r'<section id="recent".*?</section>', page, re.S)
    lists = None
    if recent:
        links = re.findall(r'<li><span class="recent-date">.*?</span>\s*<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                           recent[0], re.S)
        lists = {"merged": {url: text(title) for url, title in links if "/pull/" not in url},
                 "waiting": {url: text(title) for url, title in links if "/pull/" in url}}
        if "Proposals are unavailable" in recent[0]:
            lists["waiting"] = None
    return {text(re.search(r"<h3>(.*?)</h3>", row, re.S)[1]): roadmap_facts(row) for row in rows}, lists


def count(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


def roadmap_changes(old, new):
    """What changed in a followed roadmap, in a few words each."""
    changes = []
    for state, words in (("done", "now done"), ("partial", "started")):
        layers = [name for name, value in new["layers"].items()
                  if value == state and old["layers"].get(name, state) not in (state, "done")]
        if layers and old["layers"]:
            changes.append(f"{count(len(layers), 'layer')} {words}")
    more = new["library"] - old["library"]
    if more > 0 and new["layers"] and old["layers"]:
        changes.append(count(more, "new library PR"))
    if new["report"] > old["report"]:
        changes.append("new report")
    changes += [f"#{number} {state.lower()}" for number, state in new["pulls"].items()
                if old["pulls"] and state != old["pulls"].get(number)]
    return changes


def news_line(page, previous, day, previous_day):
    """The changes from the previous edition to this page; empty when nothing can be compared."""
    old, old_lists = facts(previous)
    new, new_lists = facts(page)
    items = []
    followed = [title for title in new if title in old]
    for title in followed:
        changes = roadmap_changes(old[title], new[title])
        if changes:
            items.append(f'<span><strong>{escape(title)}</strong> {escape(", ".join(changes))}</span>')
    for key, noun in (("merged", "roadmap merged"), ("waiting", "roadmap proposed")):
        if not (old_lists and new_lists) or old_lists[key] is None or new_lists[key] is None:
            continue
        added = [(url, title) for url, title in new_lists[key].items() if url not in old_lists[key]]
        if added:
            named = ", ".join(f'<a href="{url}">{escape(title)}</a>' for url, title in added[:NAMED])
            more = f" and {len(added) - NAMED} more" if len(added) > NAMED else ""
            noun = noun if len(added) == 1 else noun.replace("roadmap", "roadmaps")
            items.append(f"<span><strong>{len(added)} {noun}</strong> {named}{more}</span>")
    if not followed and not (old_lists and new_lists):
        return ""
    yesterday = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    since = "yesterday" if previous_day == yesterday else english_date(previous_day)
    return (f'<section class="hero news"><h2 class="eyebrow"><span></span> Since {since}</h2>\n'
            f'<p class="intro">{"".join(items) or "No change in my roadmaps and categories."}</p></section>\n')


def with_news(page, previous, day, previous_day):
    """The page with the line of its news above the followed roadmaps."""
    line = news_line(page, previous, day, previous_day)
    return page.replace('<section id="personal"', line + '<section id="personal"', 1)
