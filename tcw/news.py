"""What changed from one edition to the next.

The saved editions are read in their HTML, so that nothing else need be saved."""

from html import unescape
import re


def text(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def roadmap_facts(row):
    """The layers, last report, library pull requests and own pull requests of a followed roadmap."""
    library = re.search(r'(?:<strong>Library PRs:?</strong> |<div class="formalization" data-prs=")([\d,]+)', row)
    report = re.search(r'· report <time datetime="([^"]+)"', row)
    return {"layers": {text(name): state for state, name in
                       re.findall(r'<li class="\w+" (?:data-state|title)="(\w+)"[^>]*>(.*?)(?:<span class="layer-|</li>)', row, re.S)},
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
    if new["report"] > old["report"] and not changes:  # the layers come from the report
        changes.append("new report")
    more = new["library"] - old["library"]
    if more > 0 and new["layers"] and old["layers"]:
        changes.append("+" + count(more, "PR") + " merged")
    changes += [f"#{number} {state.lower()}" for number, state in new["pulls"].items()
                if old["pulls"] and state != old["pulls"].get(number)]
    return changes


def latest_change(title, row, today, earlier):
    """The last day when a followed roadmap changed, and its changes; None if there is none.

    row is its HTML today; earlier holds the (day, facts) of the previous editions, latest first."""
    new, day = roadmap_facts(row), today
    for older, (roadmaps, _) in earlier:
        old = roadmaps.get(title)
        if old:
            changes = roadmap_changes(old, new)
            if changes:
                return day, changes
            new, day = old, older
    return None


def new_count(kind, urls, earlier):
    """How many of these merged or waiting roadmaps are not in the previous edition."""
    lists = earlier[0][1][1] if earlier else None
    if not lists or lists[kind] is None:
        return 0
    return sum(url not in lists[kind] for url in urls)
