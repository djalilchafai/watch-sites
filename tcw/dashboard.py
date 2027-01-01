"""Render TCW as a self-contained HTML page."""

from collections import Counter
from datetime import date, timedelta
from html import escape
import re
from pathlib import Path
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import news
import watch_common  # noqa: E402  (the module shared by AIM, AMW and TCW)

FAVICON, FAVICON_LINK = watch_common.icon("tcw")
PROJECT = "https://taucetiproject.org"
GH = "https://github.com/TauCetiProject"
RECENT_DAYS = 14
RECENT_PREVIEW = 3
STALE_DAYS = 30
PROPOSALS = "https://github.com/TauCetiProject/TauCetiRoadmap/pulls"
STATUS = {
    "planned": ("Planned", "neutral"),
    "in_progress": ("In progress", "cyan"),
    "in_review": ("In review", "purple"),
    "blocked": ("Blocked", "coral"),
    "done": ("Done", "lime"),
    "closed": ("Closed", "neutral"),
}
PR_STATUS = {
    "draft": ("Draft", "neutral"),
    "open": ("Open", "cyan"),
    "merged": ("Merged", "lime"),
    "closed": ("Closed without merge", "coral"),
}
ROADMAP_PULLS = f"{GH}/TauCetiRoadmap/pull"


def link(url, label, css=""):
    attribute = f' class="{css}"' if css else ""
    return f'<a{attribute} href="{escape(url, quote=True)}">{escape(label)}</a>'


def dated(day):
    value = date.fromisoformat(day)
    return f'<time datetime="{value.isoformat()}">{watch_common.english_date(value)}</time>'


def generation_line():
    """The last line of the footer, as in AIM and AMW: source code and generation time."""
    return f'{watch_common.source_link("tcw")} · Generated on {watch_common.generated_now()}'


def upstream_url(path):
    return f"{GH}/TauCetiRoadmap/blob/main/{quote(path)}/README.md"


def last_change(title, row, earlier):
    """The day and the words of the last change seen between two editions, as (day, HTML), or None."""
    found = news.latest_change(title, row, date.today().isoformat(), earlier)
    if not found:
        return None
    day, words = found
    return day, f'<span class="rm-change">{escape(", ".join(words))}<br>{dated(day)}</span>'


def layer_change(path, changes):
    if not path or changes is None:
        return ""
    slug = path.split("/", 1)[1]
    if slug not in changes:
        return '<span class="rm-change none" aria-label="No change yet">–</span>'
    day, units = changes[slug]
    return (f'<span class="rm-change">'
            f'{units:+,} layer{"s" if abs(units) != 1 else ""} done<br>{dated(day)}</span>')


def library_text(detail):
    """The pull requests of the library for a roadmap: "1,200 library PRs merged, 2 open"."""
    activity = (detail or {}).get("activity") or {}
    merged = activity.get("total") or 0
    if not merged:
        return ""
    waiting = f', {activity["open"]} open' if activity.get("open") else ""
    return f'{merged:,} library PR{"" if merged == 1 else "s"} merged{waiting}'


def formalization_cell(entry):
    """Layers done and partial, and the share of layers done, which is Tau Ceti's own measure.

    The number of merged library pull requests is in data-prs, which news.py reads."""
    activity = (entry.get("detail") or {}).get("activity") or {}
    return f'<div class="formalization" data-prs="{activity.get("total") or 0}">{formalization_note(entry)}</div>'


def formalization_note(entry):
    if "formalization" not in entry:
        return ""
    counts = entry["formalization"]
    if not counts or not counts["layers"]:
        return '<span class="muted">Not on the roadmap board yet</span>'
    total = counts["layers"]
    if counts["unassessed"] == total:
        return f'<span class="muted">Not yet assessed · {total} layers</span>'
    percent = round(100 * counts["done"] / total)
    # One piece per layer, in their order.
    pieces = "".join(f'<i class="{state}"></i>' for _, state in entry["detail"]["layers"])
    sections = sum(map(len, (entry.get("sections") or {}).values()))
    partial = f' · {counts["partial"]} partial' if counts["partial"] else ""
    return (f'<strong>{counts["done"]}/{total} layers</strong>'
            f'<span class="muted">{partial}{f" · {sections} §" if sections else ""}</span>'
            f'<span class="rm-share"><span class="layer-bar" aria-hidden="true">{pieces}</span>{percent}%</span>')


def category_link(entry):
    if not entry.get("category"):
        return ""
    code, topic = entry["category"]
    tip = escape(f"Main category: {code} · {topic}", quote=True)
    return (f'<a class="category" href="{PROJECT}/structure.html?area={quote(code)}" '
            f'aria-label="{tip}">{escape(code)}</a>')


def links_note(entry):
    """Whether the roadmap is core, and how many other roadmaps on main need it."""
    if "core" not in entry:
        return ""
    count = f' · needed by {len(entry["needed_by"])}' if entry["needed_by"] else ""
    return f'<span class="rm-links">{"core" if entry["core"] else "not core"}{count}</span>'


def inline(text):
    """Escape upstream text and show its `code` spans."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", escape(text))


# The groups of layers of a roadmap: states, title, colour.
LAYER_GROUPS = ((("done",), "Done", "lime"), (("partial",), "Partial", "purple"),
                (("untouched", "unassessed"), "Not started", "neutral"))
SECTIONS = re.compile(r"(?<![\d.])(\d+)\.(\d+)(?!\.?\d)(?:\s*[–-]\s*(?:\d+\.)?(\d+)(?!\.?\d))?")


def cited_sections(layer, words):
    """The numbers of the sections of a layer that its report cites among what is left."""
    number = re.search(r"\d+", layer)
    found = set()
    for major, first, last in SECTIONS.findall(words):
        if number and major == number[0] and int(last or first) < 100:
            found.update(range(int(first), int(last or first) + 1))
    return found


def layer_item(layer, name, state, remaining, sections):
    """One layer and the titles of its sections, each marked done or to do when the report settles it.

    In a partial layer, the sections that the report cites are to do. The others are done only if
    it gives the section of everything that is left; otherwise they have no mark.
    news.py reads the state of the layer in data-state, and its name up to the layer-size span."""
    number = re.search(r"\d+", layer)
    titles = sections.get(number[0], []) if number else []
    words = remaining.get(layer) or ""
    cited = {f"{number[0]}.{section}" for section in cited_sections(layer, words)} if number else set()
    # In the words of the report, what is to do without giving its section.
    others = [inline(part.strip()) for part in words.split(";") if part.strip() and not SECTIONS.search(part)]
    settled = state == "done" or (state == "partial" and cited and not others)
    rows = ""
    for title in titles:
        mark = "to do" if title.split(" ")[0] in cited else "done" if settled else ""
        rows += (f'<li class="{mark.replace(" ", "")}">{escape(title)} <b>{mark}</b></li>' if mark
                 else f"<li>{escape(title)}</li>")
    rows = f"<ul>{rows}</ul>" if rows else ""
    if others:
        rows += f'<p><b>{"Also to do" if cited else "To do"}:</b> {"; ".join(others)}</p>'
    size = f" · {len(titles)} §" if titles else ""
    return (f'<li class="{state}" data-state="{state}"><strong>{inline(name)}</strong>'
            f'<span class="layer-size">{size}</span>{rows}</li>')


def details_panel(entry):
    detail = entry.get("detail")
    if not detail:
        return ""
    remaining = detail.get("remaining") or {}
    ids = detail.get("ids") or [""] * len(detail["layers"])
    groups = ""
    for states, title, color in LAYER_GROUPS:
        items = [layer_item(layer, name, state, remaining, entry.get("sections") or {})
                 for layer, (name, state) in zip(ids, detail["layers"]) if state in states]
        if items:
            groups += (f'<div class="layer-group {color}"><h4>{title} ({len(items)})</h4>'
                       f'<ul class="layer-list">{"".join(items)}</ul></div>')
    facts = []
    merged = [submission for submission in entry.get("submissions") or () if submission["state"] == "merged"]
    if merged:
        facts.append(f"<strong>Roadmap PRs</strong> {pull_request_groups(merged)}")
    if entry.get("needed_by"):
        facts.append(f'<strong>Needed by</strong>{"".join(f"<br>{escape(title)}" for title in entry["needed_by"])}')
    library = library_text(detail)
    if library:
        facts.append(escape(library))
    if detail["report"]:
        url = f'{GH}/TauCetiRoadmap/blob/main/{quote(entry["upstream"])}/STATUS.md'
        facts.append(f'{link(url, "Details ↗")} <span class="muted">· report {dated(detail["report"])}</span>')
    if not groups and not facts:
        return ""
    return f'<details class="rm-details"><summary>Layers</summary>{groups}{"".join(f"<p>{fact}</p>" for fact in facts)}</details>'


def recent_url(item):
    return upstream_url(item["id"])


def recent_row(item):
    url = recent_url(item)
    title = capitalized(item["title"])
    if item["unassessed"] == item["layers"]:
        state = f'{item["layers"]} layers · not yet assessed'
    else:
        state = f'{round(100 * item["done"] / item["layers"])}% · {item["done"]}/{item["layers"]} done'
        if item["partial"]:
            state += f' · {item["partial"]} partial'
    return (f'<li><span class="recent-date">{dated(item["date"])}</span>'
            f'{link(url, title)}<span class="muted">{state}</span></li>')


# What an open pull request waits for (the keys of tcw.waiting_for): sentence, short form.
WAITING = {
    "review": ("a review", "review"),
    "author": ("its author, after a review asked for changes", "author"),
    "approval": ("a human approval, the AI review having found no errors", "human approval"),
    "dependencies": ("the pull requests it depends on", "dependencies"),
    "scope": ("a maintainer's scope check", "scope check"),
    "hold": ("the end of a maintainer hold", "maintainer hold"),
    "draft": ("its author: it is a draft", "draft"),
    "unlabelled": ("the awaiting-review label, without which reviewers may not see it", "no label"),
}
VERDICTS = {"approve": "accepted", "changes needed": "need changes"}


def verdict_groups(verdicts):
    groups = {}
    for item in verdicts:
        groups.setdefault(VERDICTS.get(item["verdict"], item["verdict"]), []).append(item["roadmap"])
    return groups


def actual_wait(queue, verdicts):
    """What the pull request really waits for: its label, corrected by the AI verdicts."""
    if queue["waiting"] != "review" or not verdicts:
        return WAITING[queue["waiting"]][0]
    if not all(item["current"] for item in verdicts):
        return "the AI review of its latest commit"
    needing = verdict_groups(verdicts).get("need changes")
    if needing:
        return f'its author: the AI review asks for changes to {", ".join(escape(name) for name in needing)}'
    return "a human review, the AI review having accepted every roadmap it changes"


def ai_short(verdicts):
    if not verdicts:
        return "no AI verdict"
    accepted = sum(item["verdict"] == "approve" for item in verdicts)
    return f"AI: {accepted} of {len(verdicts)} roadmap{'' if len(verdicts) == 1 else 's'} accepted"


def waiting_panel(entry):
    """One short line per open pull request."""
    lines = []
    for submission in entry["submissions"]:
        queue = submission.get("queue")
        if not queue:
            continue
        number = submission["number"]
        verdicts = submission["ai"]
        short = WAITING[queue["waiting"]][1]
        lines.append(f'<p><a href="{ROADMAP_PULLS}/{number}">#{number}</a> waits for '
                     f'{actual_wait(queue, verdicts)} · {ai_short(verdicts)} · {queue["older"]} older waiting for {short}</p>')
    return f'<div class="rm-waiting">{"".join(lines)}</div>' if lines else ""


def proposal_row(item):
    queue = item.get("queue")
    waiting = f' · {WAITING[queue["waiting"]][1]} · {queue["older"]} older' if queue else ""
    return (f'<li><span class="recent-date">{dated(item["date"])}</span>'
            f'{link(item["url"], item["title"])}<span class="muted">#{item["number"]}{waiting}</span></li>')


def capitalized(text):
    return text[:1].upper() + text[1:]


# Shown by the script, for the cards of the section.
CONTROLS = ('<div class="controls" hidden><button type="button" data-open="true">Expand all</button>'
            '<button type="button" data-open="false">Collapse all</button></div>')


def recent_section(recent, earlier=()):
    if not recent or not recent["categories"]:
        return ""
    proposals = recent.get("proposals")
    stale_since = (date.today() - timedelta(days=STALE_DAYS)).isoformat()
    groups = []
    for code in recent["categories"]:
        merged = [item for item in recent["merged"] if item["arxiv"] == code]
        proposed = [item for item in proposals or () if code in item["topics"]]
        board = link(f"{PROJECT}/structure.html?area={quote(code)}", code, "category")
        if not merged and not proposed:
            groups.append(f'<p class="recent-group">{board} <span class="muted">nothing new or waiting</span></p>')
            continue
        fresh = news.new_count("merged", map(recent_url, merged), earlier)
        counts = [f"{len(merged)} merged" + (f" ({fresh} new)" if fresh else "")]
        if proposals is not None:
            fresh = news.new_count("waiting", [item["url"] for item in proposed], earlier)
            counts.append(f"{len(proposed)} waiting" + (f" ({fresh} new)" if fresh else ""))
        newest = sorted(proposed + merged, key=lambda item: item["date"], reverse=True)[:RECENT_PREVIEW]
        latest = ", ".join(escape(capitalized(item["title"])) for item in newest)
        more = "…" if len(merged) + len(proposed) > RECENT_PREVIEW else ""
        lists = ""
        if proposed:
            fresh = [item for item in proposed if item["date"] >= stale_since]
            stale = proposed[len(fresh):]
            lists += f'<h3>Waiting, open pull requests</h3><ul class="recent-list">{"".join(map(proposal_row, fresh))}</ul>'
            if stale:
                lists += (f'<details class="recent-stale"><summary>{len(stale)} opened more than {STALE_DAYS} days ago</summary>'
                          f'<ul class="recent-list">{"".join(map(proposal_row, stale))}</ul></details>')
        if merged:
            lists += f'<h3>Merged in the last {RECENT_DAYS} days</h3><ul class="recent-list">{"".join(map(recent_row, merged))}</ul>'
        groups.append(f'<details class="recent-group"><summary>{board} <strong>{" · ".join(counts)}</strong> '
                      f'<span class="muted">· latest: {latest}{more}</span></summary>{lists}</details>')
    pulls = link(PROPOSALS, "open pull requests ↗")
    if proposals is None:
        note = f"Proposals are unavailable now (GitHub limit?); see the {pulls}."
    else:
        note = f"{len(proposals)} roadmap{'' if len(proposals) == 1 else 's'} waiting in all areas; see also the {pulls}."
    return f"""<section id="recent" class="panel recent-section">
<div class="panel-top"><h2>New and waiting roadmaps in my categories</h2>
<div class="personal-totals"><span class="evidence">Merged in the last {RECENT_DAYS} days, or waiting in an open pull request</span>{CONTROLS}</div></div>
{"".join(groups)}
<p class="muted">Merged: dated by the commit adding the README. Waiting: open pull requests, category from their
metadata, with what their label says they wait for and how many older ones wait for the same. {note}</p>
</section>"""


def pull_request_groups(submissions):
    """The pull requests by state, each state named once: Merged #1 #2."""
    groups = {}
    for submission in submissions:
        groups.setdefault(submission["state"], []).append(submission)
    html = ""
    for state, members in groups.items():
        label, color = PR_STATUS[state]
        chips = ""
        for submission in members:
            number = submission["number"]
            tip = escape(f"#{number} {submission['title']} · {label}", quote=True)
            chips += f'<a class="pill {color}" href="{ROADMAP_PULLS}/{number}" aria-label="{tip}">#{number}</a>'
        html += f'<span class="pr-group {color}"><span class="pr-state">{label}</span>{chips}</span>'
    return html


def is_on_board(entry):
    submissions = entry["submissions"]
    return bool(entry["upstream"] and (not submissions or submissions[0]["state"] == "merged"))


def column_titles(entries, changes):
    """Titles of the columns of the list; a column empty in every row has none."""
    titles = ["Formalization" if any("formalization" in entry for entry in entries) else "",
              "Latest change" if changes is not None and any(map(is_on_board, entries)) else ""]
    if not any(titles):
        return ""
    return ('<div class="roadmap-head" aria-hidden="true">'
            + "".join(f"<span>{title}</span>" for title in ["Roadmap", *titles]) + "</div>")


def personal_card(entry, changes, private, earlier=()):
    submissions = entry["submissions"]
    label, color = STATUS[entry["status"]] if entry["status"] else PR_STATUS[submissions[0]["state"]]
    due = ""
    if entry["due"]:
        overdue = label not in ("Done", "Merged", "Closed", "Closed without merge") and date.fromisoformat(entry["due"]) < date.today()
        due = f' <span class="pill {"coral" if overdue else "neutral"}">{"Overdue" if overdue else "Due"} {dated(entry["due"])}</span>'
    on_board = is_on_board(entry)
    # A click on the title opens the card, as in AIM and AMW; the link to the roadmap is beside it.
    source = (f'<a class="rm-github" href="{escape(upstream_url(entry["upstream"]), quote=True)}" '
              'aria-label="Roadmap on GitHub">↗</a>') if on_board else ""
    # Without a status of its own, a roadmap has that of its pull requests, named beside them.
    status = f'<span class="pill {color}">{label}</span>' if entry["status"] else ""
    extras = ""
    if private:
        milestones = entry["milestones"]
        if milestones:
            done = sum(checked for _, checked in milestones)
            items = "".join(f'<li>{"✓" if checked else "○"} {escape(name)}</li>' for name, checked in milestones)
            extras += f'<div class="checklist"><p>{done} / {len(milestones)} milestones</p><ul>{items}</ul></div>'
        if entry["next"]:
            extras += f'<p><strong>Next</strong> {escape(entry["next"])}</p>'
        if entry["notes"]:
            extras += f'<p class="notes">{escape(entry["notes"])}</p>'
    extras = f'<div class="rm-extras">{extras}</div>' if extras else ""
    details = details_panel(entry)
    # On the row, the pull requests still to follow; the merged ones are in the panel, if there is one.
    pulls = pull_request_groups([item for item in submissions if item["state"] != "merged" or not details])
    # The latest of the changes: in the reported layers, or seen between two editions.
    change = layer_change(entry["upstream"] if on_board else "", changes)
    progress = formalization_cell(entry)
    seen = last_change(entry["title"], progress + pulls + details, earlier)
    layers_day = re.search(r'datetime="([^"]+)"', change)
    if seen and not (layers_day and layers_day[1] > seen[0]):
        change = seen[1]
    return f"""<article class="roadmap-row">
<div class="rm-title"><h3>{escape(entry["title"])}</h3>{source}{category_link(entry)}{links_note(entry)}{status}{due}{pulls}</div>
{progress}
{change}
{waiting_panel(entry)}{details}{extras}</article>"""


def area_links(areas):
    return "".join(link(f"{PROJECT}/structure.html?area={quote(code)}", f"{label} roadmaps ↗") for code, label in areas)


def personal_section(entries, changes, private, areas, earlier=()):
    counts = Counter(entry["status"] for entry in entries if entry["status"])
    pr_counts = Counter(pr["state"] for entry in entries for pr in entry["submissions"])
    totals = " ".join(
        [f'<span class="pill {color}">{counts[key]} {label.lower()}</span>'
         for key, (label, color) in STATUS.items() if counts[key]]
        + [f'<span class="pill {color}">{pr_counts[key]} {label.lower()} PR{"s" if pr_counts[key] != 1 else ""}</span>'
           for key, (label, color) in PR_STATUS.items() if pr_counts[key]]
    )
    rows = "".join(personal_card(entry, changes, private, earlier) for entry in entries)
    evidence = ""
    if pr_counts:
        live_prs = all(entry.get("prs_live") for entry in entries if entry["submissions"])
        evidence = "PR states from GitHub" if live_prs else "Last known PR states, not refreshed"
        evidence = f'<span class="evidence">{evidence}</span>'
    private_pill = '<span class="pill neutral">Private view</span>' if private else ""
    return f"""<section id="personal" class="personal-section panel">
<div class="panel-top"><h2>{"Personal roadmaps" if private else "My roadmaps"}</h2>
<div class="personal-totals">{private_pill}{totals}{evidence}{area_links(areas)}{CONTROLS}</div></div>
<div class="roadmap-list">{column_titles(entries, changes)}{rows or '<p>No roadmaps configured.</p>'}</div>
<p class="formalization-legend">One piece per layer: <span class="key done"></span>done and <span class="key partial"></span>partial, as reported by Tau Ceti;
only done layers count in the percentage.
§: sections, without a mark when the report does not tell whether they are done.</p>
</section>"""


def watch_sites(output_dir, prefix="../"):
    return watch_common.watch_sites(output_dir, "tcw", prefix)


# Search, clicks, Expand all and Collapse all.
PAGE_SCRIPT = Path(__file__).with_name("page.js").read_text(encoding="utf-8").strip()


def site_tools(up, previous=None, following=None, prefix=""):
    """Search, then all editions (up: its link; None on the listing itself, with greyed
    arrows that keep every button in place; False: no archives), previous and next
    edition. The same in AIM and AMW."""
    links = []
    if up is None:
        links.append('<span class="nav-arrow" aria-current="page" title="All editions">▲</span>')
    elif up:
        links.append(f'<a class="nav-arrow" href="{up}" aria-label="All editions" title="All editions">▲</a>')
    for neighbor, label, triangle, relation in ((previous, "Previous edition", "◀", "prev"),
                                                (following, "Next edition", "▶", "next")):
        if links and neighbor:
            links.append(f'<a class="nav-arrow" href="{prefix}{neighbor}.html" rel="{relation}" '
                         f'aria-label="{label}" title="{label}">{triangle}</a>')
        elif links:
            links.append(f'<span class="nav-arrow" aria-disabled="true" '
                         f'aria-label="{label} unavailable" title="{label} unavailable">{triangle}</span>')
    pager = ('<span class="edition-pager" role="group" aria-label="Browse editions">' + "".join(links)
             + "</span>") if links else ""
    return ('<div class="site-tools"><div class="site-search" hidden><input type="search" '
            'aria-label="Find in this page" placeholder="Roadmap, area or pull request…"></div>'
            f'{pager}</div><script>{PAGE_SCRIPT}\n{watch_common.COMMON_SCRIPT}</script>')


NAVIGATION = re.compile(r"<!-- navigation -->.*?<!-- /navigation -->", re.S)


def navigation(tools, sites):
    """The part of the header that every run rebuilds in the archives: tools and sister sites."""
    return f"<!-- navigation -->{tools}\n    {sites}<!-- /navigation -->"


def style():
    return watch_common.STYLE + Path(__file__).with_name("page.css").read_text(encoding="utf-8")


def restyle(page):
    """A saved page with the current style, site name and source link."""
    css = style()
    page = re.sub(r"<style>.*?</style>", lambda _: f"<style>{css}</style>", page, count=1, flags=re.S)
    page = re.sub(r'<a href="[^"]*">Source code on GitHub</a>', lambda _: watch_common.source_link("tcw"), page, count=1)
    return re.sub(r'(<a class="brand" href="[^"]*">).*?(</a>)',
                  lambda match: match[1] + "Tau Ceti Watch" + match[2], page, count=1, flags=re.S)


def refresh(page, day, tools, sites):
    """The archived page of day with the current tab title and icon, style, site name, tools and sister sites."""
    page = watch_common.refresh_head(page, "tcw", watch_common.english_date(day))
    return NAVIGATION.sub(lambda _: navigation(tools, sites), restyle(page), count=1)


def listing(days, tools, sites):
    """archives/index.html: every saved edition, latest first."""
    css = style()
    items = "".join(f'<li><a href="{day}.html">{dated(day)}</a></li>' for day in days)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
{FAVICON_LINK}
<title>{watch_common.page_title("tcw", "Archives")}</title>
<style>{css}</style>
</head>
<body>
<header class="site-header">
  <div class="shell header-layout">
    <a class="brand" href="../">Tau Ceti Watch</a>
    {navigation(tools, sites)}
  </div>
</header>
<main id="top" class="shell">
  <section class="panel archive-section"><div class="panel-top"><h2>All editions</h2></div>
    <ul class="archive-list">{items}</ul>
  </section>
</main>
<footer class="shell site-footer">
  Independent dashboard: each edition is the public page as published that day.<br>
  {generation_line()}
</footer>
</body>
</html>
"""


def render(data, entries, changes, live, private, areas, recent, sites="", tools="", home="#top",
           earlier=()):
    """Show the roadmaps in entries first; a public page omits milestones, next actions and notes.

    earlier holds the (day, facts) of the previous editions, latest first, to tell what changed."""
    origin = "Tau Ceti's published feeds" if live else "a bundled snapshot of Tau Ceti's feeds"
    stamp = date.today().isoformat()
    updated_tip = escape(f'Page built {watch_common.english_date(date.today())} from {origin}: library {data["library_date"]}, '
                         f'roadmaps {data["roadmap_date"]}', quote=True)
    library_tip = escape(f'Library commit {data["library_commit"][:7]}', quote=True)
    roadmap_tip = escape(f'Roadmap commit {data["roadmap_commit"][:7]}, '
                         f'assessed library {data["assessment_library_commit"][:7]}', quote=True)
    counts_feed = f'<a href="{PROJECT}/data/library-counts.json" title="{library_tip}">library counts</a>'
    roadmap_feed = f'<a href="{PROJECT}/static/roadmap-completion.json" title="{roadmap_tip}">roadmap completion</a>'
    css = style()
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
{FAVICON_LINK}
<title>{watch_common.page_title("tcw", watch_common.english_date(date.today()) + (" – Personal" if private else ""))}</title>
<style>{css}</style>
</head>
<body>
<header class="site-header">
  <div class="shell header-layout">
    <a class="brand" href="{home}">Tau Ceti Watch</a>
    <span class="updated" title="{updated_tip}">{dated(stamp)}</span>
    {navigation(tools, sites)}
  </div>
</header>
<main id="top" class="shell">
  <section class="hero">
    <h1 class="sr-only">Tau Ceti Watch</h1>
    <p class="intro">Automatic updates on the <a href="{PROJECT}/structure.html">roadmaps</a> of
      <a href="{GH}/TauCeti">Tau Ceti</a>, a library of formal mathematics in Lean 4 built on Mathlib.</p>
  </section>
{personal_section(entries, changes, private, areas, earlier)}
{recent_section(recent, earlier)}
</main>
<footer class="shell site-footer">
  Data from Tau Ceti: {counts_feed} · {roadmap_feed} · Independent dashboard<br>
  {generation_line()}
</footer>
</body>
</html>
"""
