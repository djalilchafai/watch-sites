"""The saved editions: reading, checking, merging, and rebuilding their pages."""
import calendar
import logging
import re
from datetime import date, datetime, timedelta

import digests
import html_pages
import private_files
import watch_common


def validate_record(record):
    """Validate a saved edition before rewriting any public HTML."""
    if not isinstance(record, dict):
        raise ValueError("A saved edition must be a JSON object")
    for key in ('generated_at', 'window_start', 'archive', 'digest'):
        if key not in record:
            raise ValueError("Incomplete saved edition: " + key)
    html_pages.archive_time(record['archive'])
    generated = datetime.fromisoformat(record['generated_at'])
    start = datetime.fromisoformat(record['window_start'])
    if generated.tzinfo is None or start.tzinfo is None or start > generated:
        raise ValueError("Inconsistent dates in a saved edition")
    digests.validate_digest(record['digest'], generated.astimezone(private_files.PARIS).date())
    if record['digest']['status'] == 'failed':
        raise ValueError("A failed research run cannot be republished")
    if not isinstance(record.get('code', ''), str) or len(record.get('code', '')) > 60:
        raise ValueError("code must be a short text")
    collection = record.get('collection', [])
    if not isinstance(collection, list) or not all(
            isinstance(c, list) and len(c) == 4 and c[0] in html_pages.CHANNELS
            and type(c[1]) is int and type(c[2]) is int and 0 <= c[1] <= c[2]
            and isinstance(c[3], list) and len(c[3]) <= min(html_pages.MAX_MISSING, c[2] - c[1])
            and all(isinstance(n, str) and 0 < len(n) <= 100 for n in c[3]) for c in collection):
        raise ValueError("collection must list [channel, read, configured, names not read]")
    if record.get('retrospective'):
        validate_history_record(record)
    elif record['archive'].endswith('-retrospective.html'):
        raise ValueError("A retrospective archive must be marked as such")


def record_page(record, archive_names, archive, sites=''):
    """The HTML page of a validated record: its archive page, or the index."""
    options = {}
    if record.get("retrospective"):
        options = {"window_end": datetime.fromisoformat(record["window_end"]).astimezone(private_files.PARIS),
                   "edition_date": date.fromisoformat(record["edition_date"]), "retrospective": True}
    return html_pages.page(record['digest'], datetime.fromisoformat(record['generated_at']).astimezone(private_files.PARIS),
                           datetime.fromisoformat(record['window_start']).astimezone(private_files.PARIS), archive_names,
                           archive=archive, current_archive=record['archive'], sites=sites,
                           collection=record.get('collection'), code=record.get('code', ''), **options)


def saved_editions(root):
    """Every saved edition, validated, by archive name."""
    records = {}
    for path in sorted((root / 'private').glob('edition-*.json')):
        if path.is_symlink():
            raise ValueError("symbolic link not allowed for an edition: " + path.name)
        # A foreign JSON is not silently treated as an edition by its contents.
        name = path.name[len('edition-'):-len('.json')] + '.html'
        if not re.fullmatch(html_pages.ARCHIVE_PATTERN, name):
            logging.warning("Unrecognized file, left untouched: %s", path.name)
            continue
        try:
            record = private_files.load(path)
            validate_record(record)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ValueError("Invalid saved edition %s: %s" % (path.name, exc)) from None
        if record['archive'] != name:
            raise ValueError("Inconsistent name in edition: " + path.name)
        records[name] = record
    return records


def render_saved(root, latest_override=None):
    """Rebuild saved HTML without research or changes to private edition state.

    The caller holds run.lock. All records are validated and all pages rendered
    before public files are touched. Only the pages whose content changed are
    written, each atomically, the index last. A whole-site multi-file
    transaction is not promised in case of a disk error during publication.
    """
    public = private_files.output_directory(root, private_files.runtime_config(root))
    latest_path = root / 'private/latest.json'
    if latest_override is None and (not latest_path.is_file() or latest_path.is_symlink()):
        raise ValueError("No saved latest edition. Use --demo to see the template, "
                         "or run a normal research first.")
    latest = private_files.load(latest_path) if latest_override is None else latest_override
    validate_record(latest)
    records = saved_editions(root)
    if latest['archive'] in records and latest != records[latest['archive']]:
        raise ValueError("latest.json and its archived edition do not match; no page changed")
    records[latest['archive']] = latest
    archive_names = html_pages.public_archive_names(list(records) +
                                                    [p.name for p in (public / 'archives').glob('*.html')])
    old_only = set(archive_names) - set(records)
    top, deep = watch_common.watch_sites(public, 'aim', '../'), watch_common.watch_sites(public, 'aim', '../../')
    pages = {public / 'archives' / name: record_page(record, archive_names, True, deep)
             for name, record in records.items()}
    pages[public / 'browse.html'] = html_pages.browse_page(records, archive_names, sites=top)
    pages[public / 'index.html'] = record_page(latest, archive_names, False, top)
    # All saved data is valid, and every page was rendered successfully.
    written = sum(private_files.atomic_write(path, content, mode=0o644) for path, content in pages.items())
    if old_only:
        logging.warning("%d HTML archive(s) without JSON data: previous rendering kept", len(old_only))
    logging.info("HTML rendering: %d of %d page(s) changed and written in %s; no Codex call",
                 written, len(pages), public)
    return written


def same_day_editions(root, now):
    records = []
    for path in sorted((root / 'private').glob('edition-*.json')):
        record = private_files.load(path)
        if (not record.get('retrospective') and
                datetime.fromisoformat(record['generated_at']).astimezone(private_files.PARIS).date() == now.date()):
            validate_record(record)
            records.append(record)
    return records


def refresh_summary(items, status):
    summary = 'Today’s research: ' + '; '.join(item['title'].rstrip('. ') for item in items) + '.'
    if status == 'partial':
        summary += ' Coverage remains incomplete; see the source notes below.'
    return summary


def merge_refresh(digest, editions):
    """Keep saved news when a refresh only finds incremental news or coverage gaps."""
    saved = []
    for record in editions:
        for item in record['digest']['items']:
            urls = {s['url'] for s in item['sources']}
            saved = [old for old in saved if old['title'] != item['title'] and
                     not urls.intersection(s['url'] for s in old['sources'])]
            saved.append(item)
    items = list(digest['items'])
    retained = 0
    for item in saved:
        urls = {s['url'] for s in item['sources']}
        if any(item['title'] == new['title'] or
               urls.intersection(s['url'] for s in new['sources']) for new in items):
            continue
        if len(items) < 6:
            items.append(item)
            retained += 1
    if retained:
        digest = dict(digest, items=items,
                      status='partial' if digest['status'] == 'partial' else 'ok',
                      summary=refresh_summary(items, digest['status']),
                      coverage=list(digest['coverage']) + [
                          str(retained) + ' entries retained from earlier editions today; '
                          'their sources were consulted in those editions, not necessarily during this refresh.'])
    return digest


def previous_month(day):
    """Same day in the preceding calendar month, clamped at month end."""
    year, month = (day.year - 1, 12) if day.month == 1 else (day.year, day.month - 1)
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def history_window(day):
    """A complete Paris civil day, including 23/25-hour DST days."""
    start = datetime.combine(day, datetime.min.time(), tzinfo=private_files.PARIS)
    end = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=private_files.PARIS)
    return start, end


def history_archive(day):
    return day.strftime("%Y%m%d") + "-retrospective.html"


def validate_history_record(record):
    """Structural/date checks only, never a factual verification of a source."""
    if record.get("retrospective") is not True:
        raise ValueError("Historical edition not marked as retrospective")
    day = date.fromisoformat(record["edition_date"])
    start, end = history_window(day)
    if (record["archive"] != history_archive(day)
            or datetime.fromisoformat(record["window_start"]) != start
            or datetime.fromisoformat(record["window_end"]) != end):
        raise ValueError("Inconsistent historical window or archive name")
    generated = datetime.fromisoformat(record["generated_at"])
    if generated.tzinfo is None or generated < end:
        raise ValueError("A historical day must be over before it is rebuilt")
    for item in record["digest"]["items"]:
        # An undated lead cannot be assigned to a historical day reliably.
        if item["published_date"] != day.isoformat():
            raise ValueError("A historical item must carry an established date matching the processed day")
    return start, end
