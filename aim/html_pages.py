"""The public pages: an edition, the archive browser, and their pieces. Their style and
script are page.css and page.js, after what the three sites share."""
import calendar
import hashlib
import html
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import private_files
import watch_common

FAVICON, FAVICON_LINK = watch_common.icon("aim")
# The style and the script of the pages, within them: they work alone, even from a file.
PAGE_CSS = watch_common.STYLE + Path(__file__).with_name("page.css").read_text(encoding="utf-8")
PAGE_JS = Path(__file__).with_name("page.js").read_text(encoding="utf-8")
ARCHIVE_PATTERN = r"(?:\d{8}T\d{6}Z-[0-9a-f]{8}|\d{8}-retrospective)\.html"
MONTHS_EN = watch_common.MONTHS
english_date = watch_common.english_date


def archive_time(name):
    """Return a genuine UTC timestamp, never a free-form path."""
    if not isinstance(name, str) or not re.fullmatch(ARCHIVE_PATTERN, name):
        raise ValueError("Invalid archive name")
    if name.endswith("-retrospective.html"):
        day = datetime.strptime(name[:8], "%Y%m%d")
        return day.replace(tzinfo=private_files.PARIS).astimezone(timezone.utc)
    return datetime.strptime(name[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def public_archive_names(names):
    valid = set()
    for name in names:
        try:
            archive_time(name)
        except (TypeError, ValueError):
            continue
        valid.add(name)
    return sorted(valid, key=lambda name: (archive_time(name), name), reverse=True)


def item_anchor(item, number):
    # Stable when the same saved edition is rendered again.
    key = str(number) + "\n" + item["title"] + "\n" + item["author"]
    return "item-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


GITHUB_LINK = watch_common.source_link("aim")
# The footer, as in AMW and TCW: what the site is; its source code and generation time.
ABOUT = ('<strong>Automated digest, not reviewed, and may contain errors. Tries to record public posting '
         'dates and does not assess correctness or priority of results.</strong>')


def generation_line(generated, code=''):
    return (GITHUB_LINK + ' · Generated on ' + english_date(generated) + generated.strftime(' · %H:%M %Z')
            + watch_common.code_stamp(code))


def edition_navigation(names, current, archive=False, up=None, label='Browse editions'):
    """All editions (up; None on the calendar itself, with greyed arrows that keep every
    button in place), then adjacent saved editions, not invented calendar days.
    Ordinary HTML links."""
    names = public_archive_names(names)
    href_prefix = '' if archive else 'archives/'
    index = names.index(current) if current in names else -1
    older = names[index + 1] if index >= 0 and index + 1 < len(names) else None
    newer = names[index - 1] if index > 0 else None
    def neighbor(name, direction, rel, arrow):
        if name is None:
            return ('<span class="pager-link is-disabled" aria-disabled="true" aria-label="'
                    + direction + ' unavailable">' + arrow + '</span>')
        local = archive_time(name).astimezone(private_files.PARIS)
        description = direction + ' — ' + english_date(local)
        return ('<a class="pager-link" rel="' + rel + '" href="' + href_prefix + name
                + '" aria-label="' + html.escape(description, quote=True)
                + '" title="' + html.escape(description, quote=True) + '">' + arrow + '</a>')
    top = ('<span aria-current="page" title="All editions">▲</span>' if up is None
           else '<a href="' + up + '" aria-label="All editions" title="All editions">▲</a>')
    return ('<span class="edition-pager" role="group" aria-label="' + html.escape(label, quote=True) + '">'
            + top + neighbor(older, 'Earlier edition', 'prev', '◀')
            + neighbor(newer, 'Later edition', 'next', '▶') + '</span>')


def archive_search_text(record):
    """Public digest text only; no configuration, prompts, logs or source notes."""
    if record is None:
        return ''
    digest = record['digest']
    fields = [digest['summary']]
    for item in digest['items']:
        fields.extend(item[k] or '' for k in ('title', 'author', 'published_date', 'summary', 'interest', 'claim_status', 'limits'))
        for source in item['sources']:
            fields.extend((source['label'], source['url']))
    return ' '.join(fields)


def archive_calendar(year, month, names):
    """Monday-first month; available dates link directly to the newest edition that day."""
    by_day = {}
    for name in public_archive_names(names):
        local = archive_time(name).astimezone(private_files.PARIS)
        if local.year == year and local.month == month:
            by_day.setdefault(local.day, name)
    e = html.escape
    parts = ['<table class="month-calendar"><caption>' + MONTHS_EN[month - 1] + ' ' + str(year)
             + '</caption><thead><tr>']
    for full in ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'):
        parts.append('<th scope="col"><abbr title="' + full + '">' + full[:2] + '</abbr></th>')
    parts.append('</tr></thead><tbody>')
    for week in calendar.Calendar(firstweekday=0).monthdayscalendar(year, month):
        parts.append('<tr>')
        for day in week:
            if not day:
                cell = '<span aria-hidden="true">·</span>'
            elif day in by_day:
                target = date(year, month, day)
                label = 'Open edition for ' + english_date(target)
                cell = ('<a href="archives/' + by_day[day] + '" aria-label="' + e(label, quote=True)
                        + '">' + str(day) + '</a>')
            else:
                cell = '<span class="calendar-empty" title="No saved edition">' + str(day) + '</span>'
            parts.append('<td>' + cell + '</td>')
        parts.append('</tr>')
    parts.append('</tbody></table><p class="calendar-note">Linked dates have saved editions.</p>')
    return ''.join(parts)


# TeX formulas between dollars, as written in the digests ($n$, $n^{1-\varepsilon}$);
# a dollar amount ($240 per question, $6,300 to $9,600, $10M) is not one: a $ followed
# by a number is a formula only if the number is followed by a sign or a small letter.
MATH = re.compile(r'\$(?!\d[\d,.]*(?![\d<>=+\-^_*/\\{}a-z]))([^$\n]*?\S)\$')
MATHJAX = """<script>
window.MathJax = {
  loader: {load: ["ui/safe"]},
  tex: {inlineMath: [["\\\\(", "\\\\)"]], displayMath: []},
  options: {safeOptions: {allow: {URLs: "none", classes: "none", cssIDs: "none", styles: "none"}}}
};
</script>
<script defer src="https://cdn.jsdelivr.net/npm/mathjax@4.1.3/tex-chtml.js"></script>
"""


def tex(text):
    """Escaped text whose formulas become \\(…\\) for MathJax, which reads nothing else."""
    parts = MATH.split(text)
    return ''.join(html.escape(part) if i % 2 == 0 else '\\(' + html.escape(part) + '\\)'
                   for i, part in enumerate(parts))


def with_mathjax(document):
    """MathJax (from a CDN) only in a page that has a formula."""
    return document.replace('</head>', MATHJAX + '</head>', 1) if '\\(' in document else document


def browse_page(records, names, demo=False, sites=''):
    """Static all-edition search/calendar; works from file:// without any fetch."""
    names = public_archive_names(names)
    e = html.escape
    months = sorted({archive_time(name).astimezone(private_files.PARIS).strftime('%Y-%m') for name in names}, reverse=True)
    total = sum(len(record['digest']['items']) for record in records.values())
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<meta name="color-scheme" content="light">',
             FAVICON_LINK,
             '<title>' + watch_common.page_title("aim", "Archives") + '</title><style>' + PAGE_CSS + '</style></head><body>',
             '<a class="skip-link" href="#main">Skip to archive</a>',
             '<header class="masthead"><div class="shell masthead-inner">',
             '<div class="masthead-brand"><a class="brand" href="index.html">AI &amp; Maths Watch</a></div>',
             '<nav class="nav" aria-label="Main navigation"><div class="site-tools">',
             '<div class="navbar-search site-search" data-archive-search hidden><label class="sr-only" for="archive-search">Search all editions</label>',
             '<input id="archive-search" type="search" placeholder="Topic, researcher or keyword…" autocomplete="off">',
             '</div>' + edition_navigation([], None) + '</div></nav>' + sites + '</div></header>',
             '<div class="shell"><section class="hero"><p class="eyebrow">Research library</p>',
             '<h1>Browse the watch</h1><p class="dek">Find an edition, a researcher or a research topic.</p>',
             '<div class="edition-meta"><span>' + str(len(names)) + ' saved editions · ' + str(total)
             + ' indexed entries · ' + str(len(months)) + ' months</span></div></section>']
    if demo:
        parts.append('<aside class="demo-banner"><strong>FICTIONAL DEMO.</strong> No research was performed. '
                     'Every entry is a layout example, not news.</aside>')
    parts += ['<main id="main"><section class="archive-toolbar" data-archive-tools hidden aria-label="Search saved editions">',
              '<div class="filter-field"><label for="archive-month">Month</label>',
              '<select id="archive-month"><option value="">All months</option>']
    for month in months:
        year, number = (int(x) for x in month.split('-'))
        parts.append('<option value="' + month + '">' + MONTHS_EN[number - 1] + ' ' + str(year) + '</option>')
    parts += ['</select></div><div class="filter-field"><label for="archive-kind">Edition type</label>',
              '<select id="archive-kind"><option value="">All types</option><option value="daily">Daily</option>',
              '<option value="retrospective">Retrospective</option></select></div>',
              '<button type="button" id="archive-reset">Reset</button>',
              '<p class="search-count" id="archive-count" role="status" aria-live="polite"></p></section>',
              '<noscript><p class="search-hint">Calendars, edition links and panels work without JavaScript. '
              'Enable JavaScript for full-text filtering.</p></noscript>',
              '<p class="search-hint">Search matches whole editions, including text inside closed entries. '
              'Retrospective pages were reconstructed later; they were not published on their target date.</p>',
              '<nav class="month-jumps" aria-label="Jump to month">']
    for month in months:
        year, number = (int(x) for x in month.split('-'))
        parts.append('<a href="#month-' + month + '">' + MONTHS_EN[number - 1] + ' ' + str(year) + '</a>')
    parts += ['</nav><p class="empty-state" id="archive-no-results" hidden>No saved edition matches these filters.</p>']
    if not names:
        parts.append('<p class="empty-state">No saved editions yet.</p>')
    for month in months:
        year, number = (int(x) for x in month.split('-'))
        group = [name for name in names if archive_time(name).astimezone(private_files.PARIS).strftime('%Y-%m') == month]
        parts += ['<section class="archive-month" id="month-' + month + '" data-month="' + month + '">',
                  '<h2>' + MONTHS_EN[number - 1] + ' ' + str(year) + '</h2><div class="month-layout">',
                  '<aside class="calendar-card">' + archive_calendar(year, number, group) + '</aside>',
                  '<div class="archive-results">']
        for name in group:
            record = records.get(name)
            local = archive_time(name).astimezone(private_files.PARIS)
            retrospective = name.endswith('-retrospective.html')
            kind = 'retrospective' if retrospective else 'daily'
            label = 'Retrospective' if retrospective else 'Daily · ' + local.strftime('%H:%M %Z')
            count = len(record['digest']['items']) if record is not None else None
            searchable = local.strftime('%Y-%m-%d') + ' ' + english_date(local) + ' ' + label + ' ' + archive_search_text(record)
            parts += ['<details class="archive-edition" id="edition-' + name[:-5] + '" data-kind="' + kind
                      + '" data-search="' + e(searchable, quote=True) + '">',
                      '<summary><span><strong>' + e(english_date(local)) + '</strong><small>' + e(label)
                      + (' · ' + str(count) + (' entry' if count == 1 else ' entries') if count is not None else ' · Legacy HTML')
                      + '</small></span><span class="toggle-icon" aria-hidden="true"></span></summary>',
                      '<div class="archive-edition-body"><p><a class="edition-open" href="archives/' + name + '">Open this edition →</a></p>']
            if record is None:
                parts.append('<p>Only the saved HTML is available. Full-text search is unavailable for this edition.</p>')
            else:
                digest = record['digest']
                if retrospective:
                    generated = datetime.fromisoformat(record['generated_at']).astimezone(private_files.PARIS)
                    parts.append('<p class="record-note">Reconstructed on ' + e(english_date(generated))
                                 + generated.strftime(' · %H:%M %Z') + '.</p>')
                parts.append('<p>' + e(digest['summary']) + '</p><ul class="archive-titles">')
                for number, item in enumerate(digest['items'], 1):
                    parts.append('<li><a href="archives/' + name + '#' + item_anchor(item, number) + '">'
                                 + tex(item['title']) + '</a><span>' + e(item['author']) + '</span></li>')
                parts.append('</ul>')
            parts.append('</div></details>')
        parts.append('</div></div></section>')
    latest = max(records.values(), key=lambda record: datetime.fromisoformat(record['generated_at']),
                 default=None)
    parts += ['</main><footer class="footer"><p>' + ABOUT + '<br>'
              + (generation_line(datetime.fromisoformat(latest['generated_at']).astimezone(private_files.PARIS), latest.get('code', ''))
                 if latest else GITHUB_LINK) + '</p></footer></div>',
              '<script>' + PAGE_JS + '</script></body></html>\n']
    return with_mathjax('\n'.join(parts))


def page(digest, generated, start, archive_names, archive=False, demo=False,
         current_archive=None, window_end=None, retrospective=False, edition_date=None, sites='',
         collection=None, code=''):
    """Render trusted structure and escaped plain text; MathJax only if there is a formula."""
    e = html.escape
    date_label = english_date(edition_date if retrospective else generated)
    stamp = english_date(generated) + generated.strftime(" · %H:%M %Z")
    window_end = window_end or generated
    archive_names = public_archive_names(archive_names)
    status_labels = {"ok": "News found", "no_news": "No substantive news found",
                     "partial": "Partial coverage", "failed": "Research unavailable"}
    status_label = "Layout preview" if demo else status_labels[digest["status"]]
    status_class = digest["status"]
    channels = ''
    if collection is not None:
        # Counted coverage replaces the single "partial" badge: the badge says what was found,
        # the channels what was read, and the model's own reservation links to its notes.
        if digest["status"] == "partial":
            status_label, status_class = ("News found", "ok") if digest["items"] else (
                "No substantive news found", "no_news")
        chips = []
        for name, read, total, missing in collection:
            label, unit = CHANNEL_LABELS[name]
            full = f'{name}: {read} of {total} {unit}'
            chip = label + ' ' + str(read) + '/' + str(total)
            if read == total:
                chips.append('<abbr class="channel channel-' + name.lower() + '" title="' + e(full, quote=True)
                             + '">' + chip + '</abbr>')
                continue
            # A channel not fully read opens, on a click, the names not read.
            names = ', '.join(missing) if missing else 'not recorded'
            chips.append('<details class="channel-more"><summary class="channel channel-' + name.lower()
                         + ' channel-short" title="' + e(full + '. Click for details.', quote=True) + '">'
                         + chip + '</summary><div class="channel-popover">' + e(full) + '.<br>'
                         + ('Not readable: ' if name == 'Web' else 'Not read: ')
                         + e(names) + '.<br><a href="#coverage">Coverage notes</a></div></details>')
        channels = ''.join(chips)
        if digest["status"] == "partial":
            channels += ('<a class="channel channel-short" href="#coverage" '
                         'title="Research limited: see the coverage notes">Limited</a>')
        channels = '<span class="channels">' + channels + '</span>'
    count = len(digest["items"])
    source_count = len({source["url"] for item in digest["items"] for source in item["sources"]})
    home = "../index.html" if archive else "index.html"
    # A dated document gives durable item permalinks; index.html changes daily.
    item_link_base = ""
    if not archive and not demo and current_archive in archive_names:
        item_link_base = "archives/" + current_archive
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta name="description" content="A daily research digest on AI and mathematics, with sources and caveats.">',
        '<meta name="color-scheme" content="light">',
        FAVICON_LINK,
        "<title>" + ("FICTIONAL DEMO – " if demo else "") + watch_common.page_title("aim", date_label) + "</title>",
        "<style>" + PAGE_CSS + "</style></head><body>",
        '<a class="skip-link" href="#main">Skip to research updates</a>',
        '<header class="masthead"><div class="shell masthead-inner">',
        '<div class="masthead-brand"><a class="brand" href="' + home + '">AI &amp; Maths Watch</a>',
        '<time class="edition-date" datetime="'
        + (edition_date if retrospective else generated).strftime('%Y-%m-%d') + '">' + e(date_label) + '</time></div>',
        '<nav class="nav" aria-label="Edition navigation">',
    ]
    parts.append('<div class="site-tools">')
    if count:
        parts.append('<div class="daily-search site-search" data-daily-search hidden>'
                     '<input type="search" id="daily-search" aria-label="Find in this edition" '
                     'placeholder="Topic, researcher or keyword…"></div>')
    if not demo and archive_names:
        month = ('#month-' + archive_time(current_archive).astimezone(private_files.PARIS).strftime('%Y-%m')
                 if current_archive in archive_names else '')
        parts.append(edition_navigation(archive_names, current_archive, archive,
                                        up=('../' if archive else '') + 'browse.html' + month))
    parts.append('</div></nav>' + sites + '</div></header><div class="shell">')
    if demo:
        parts.append('<aside class="demo-banner"><strong>FICTIONAL DEMO.</strong> '
                     'No research was performed. All entries below are layout examples, not news.</aside>')
    if retrospective:
        parts.append('<aside class="demo-banner"><strong>Retrospective — '
                     + e(date_label) + '.</strong> Reconstructed on ' + e(stamp)
                     + '. This is not an edition published on that historical date. '
                     + 'Coverage is limited to sources that can be found and checked now.</aside>')
    parts += [
        '<section class="hero" aria-label="Edition overview">',
        ('<p class="eyebrow">Retrospective research digest</p>' if retrospective
         else '<p class="eyebrow">Archived edition</p>' if archive else ''),
        '<p class="dek">Automatic updates on artificial intelligence for mathematical research, '
        'proof discovery and formal verification, with links to papers, code and tools.</p>',
        '</section><main id="main">',
        '<section aria-labelledby="updates-heading"><div class="section-header">',
        '<h2 id="updates-heading">' + (str(count) + (' entry' if count == 1 else ' entries') + ' · '
        + str(source_count) + (' linked source' if source_count == 1 else ' linked sources')
        if count else 'No entries in this edition') + '</h2>',
        '<div class="edition-meta">',
        # The number of entries already says that news was found: the badge is kept for the other cases.
        ('' if status_label == "News found" else
         '<span class="status status-' + e(status_class, quote=True) + '">' + e(status_label) + '</span>'),
        '</div>', channels,
        '<div class="controls" data-panel-controls hidden>',
        '<button type="button" data-open="true" aria-controls="stories">Expand all</button>',
        '<button type="button" data-open="false" aria-controls="stories">Collapse all</button>',
        '</div></div><div class="stories" id="stories">',
    ]
    for number, item in enumerate(digest["items"], start=1):
        anchor = item_anchor(item, number)
        published = item["published_date"]
        if published:
            publication = ('<time datetime="' + e(published, quote=True) + '">'
                           + e(english_date(date.fromisoformat(published))) + '</time>')
        else:
            publication = 'date not established'
        n_sources = len(item["sources"])
        parts += [
            '<details class="notice" id="' + anchor + '">',
            '<summary class="notice-summary"><span class="notice-heading">',
            '<span class="notice-title">' + tex(item["title"]) + '</span>',
            '<span class="notice-meta"><span class="notice-author">' + e(item["author"]) + '</span>',
            '<span>Published: ' + publication + '</span><span class="source-count">'
            + str(n_sources) + (' source' if n_sources == 1 else ' sources') + '</span></span></span>',
            '<span class="toggle-icon" aria-hidden="true"></span></summary>',
            '<div class="notice-body"><p class="story-abstract">' + tex(item["summary"]) + '</p>',
            '<section class="relevance"><h3>Research relevance:</h3><p>' + tex(item["interest"]) + '</p></section>',
            '<section class="evidence" aria-label="Evidence and caveats"><dl>',
            '<dt>Claim status:</dt><dd>' + tex(item["claim_status"]) + '</dd>',
            '<dt>Limitations:</dt><dd>' + tex(item["limits"]) + '</dd></dl></section>',
            '<section><h3>Sources &amp; further reading</h3><ul class="sources-list">',
        ]
        for source in item["sources"]:
            url = private_files.safe_url(source["url"])
            domain = urlsplit(url).hostname or "Source"
            parts.append('<li><a rel="noreferrer" href="' + e(url, quote=True) + '"><span>'
                         + e(source["label"]) + '<span class="source-domain">' + e(domain)
                         + '</span></span><span class="external-arrow" aria-hidden="true">↗</span></a></li>')
        parts += ['</ul></section><div class="item-tools"><a href="' + item_link_base + '#' + anchor
                  + '">Link to this entry</a></div></div></details>']
    if not count:
        heading = ("No substantive news found" if digest["status"] == "no_news"
                   else "No items available with the current coverage")
        parts.append('<div class="empty-state"><h3>' + heading + '</h3><p>'
                     'See the coverage notes below. Missing access is not evidence that nothing happened.</p></div>')
    parts += ['</div></section><div class="supplement">',
              '<p class="about-line" title="Automated checks cover data structure and HTML escaping only; '
              'facts, links and scientific assessments still require verification.">' + ABOUT + '</p>',
              '<details class="utility" id="coverage">',
              # Last line: the source and date, then the notes, unfolded on a click.
              '<summary class="footer-line"><span>' + generation_line(generated, code)
              + ' · <span class="utility-more">Coverage and limitations</span></span>'
              '<span class="toggle-icon" aria-hidden="true"></span></summary>',
              '<div class="utility-body"><ul>']
    parts += ['<li>' + e(line) + '</li>' for line in digest["coverage"]]
    parts += ['</ul><p class="coverage-window">Requested coverage window: '
              + e(start.isoformat()) + ' — ' + e(window_end.isoformat()) + '.</p>',
              '<p>Public web research; coverage is not exhaustive.</p>',
              '</div></details>']
    parts += ['</div>',
              '</main></div><script type="text/javascript">' + PAGE_JS + watch_common.PREVIEW_SCRIPT + '</script></body></html>\n']
    return with_mathjax('\n'.join(parts))


CHANNELS = ('GitHub', 'Web', 'X', 'Bluesky', 'Mastodon')
MAX_MISSING = 30
# Short labels on the page; the full name shows on hover.
CHANNEL_LABELS = {'GitHub': ('GH', 'organizations read'),
                  'Web': ('Web', 'websites read, with a browser when they need JavaScript, checked by the program before '
                                 'the research (not a record of the pages the research opened)'),
                  'X': ('X', 'accounts read'), 'Bluesky': ('BS', 'accounts read'),
                  'Mastodon': ('MA', 'accounts read')}


def collection_counts(github, social_feeds, x_feeds, web=(0, [])):
    """What AIM read itself, by channel: [name, read, configured, names not read]. Counted by the
    program, not judged by the model. An account cut short after its first page counts as read;
    X appears only when credentials are configured. github and web are (configured, names missing)."""
    counts = [[name, total - len(missing), total, missing[:MAX_MISSING]]
              for name, (total, missing) in (('GitHub', github), ('Web', web)) if total]
    feeds = {'X': x_feeds if private_files.TWITTER_OPTIONS['credentials'] else [],
             'Bluesky': [f for f in social_feeds if f['network'] == 'bluesky'],
             'Mastodon': [f for f in social_feeds if f['network'] == 'mastodon']}
    for name in feeds:
        if feeds[name]:
            missing = [f['actor'] for f in feeds[name] if f['status'] == 'unavailable']
            counts.append([name, len(feeds[name]) - len(missing), len(feeds[name]), missing[:MAX_MISSING]])
    return counts
