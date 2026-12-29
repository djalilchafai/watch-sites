"""The rebuilding of past days, one by one (--bootstrap-month)."""
import logging
import uuid
from datetime import date, datetime, timedelta, timezone

import digests
import edition_files
import engines
import private_files
import prompts
import source_list
import watch_bluesky
import watch_mastodon
import watch_twitter
import watch_common


def build_history_prompt(root, day, generated):
    sources = source_list.source_prompt_entries(root)
    start, end = edition_files.history_window(day)
    previous_items = []
    for path in sorted((root / "private").glob("edition-*.json")):
        edition = private_files.load(path)
        prior_end = datetime.fromisoformat(edition.get("window_end", edition["generated_at"]))
        if prior_end.tzinfo is None:
            raise ValueError("Previous date has no time zone")
        # Do not leak newer editions into a historical assignment or discard an
        # old item just because a later daily edition mentioned the same source.
        if not start - timedelta(days=14) <= prior_end <= start:
            continue
        for item in edition["digest"]["items"]:
            previous_items.append({"title": item["title"], "date": item["published_date"],
                                   "urls": [source["url"] for source in item["sources"]]})
    context = {"now": generated.isoformat(), "edition_date": day.isoformat(),
               "window_start": start.isoformat(), "window_end": end.isoformat(),
               "window_end_exclusive": True, "mode": "retrospective",
               "sources_to_check": sources, "previous_items": previous_items[-84:],
               "official_research_channels": {lab: urls[0] or 'https://github.com/' + urls[2]
                                              for lab, urls in source_list.PRIORITY_RESEARCH_CHANNELS.items()},
               "direct_social_feeds": watch_bluesky.collect_bluesky(root, start, end) + watch_mastodon.collect_mastodon(root, start, end),
               "direct_x_feeds": watch_twitter.collect_twitter(root, start, end),
               "output_language": "English (en)"}
    instructions = """

MANDATORY OUTPUT LANGUAGE: English (en).
HISTORICAL RECONSTRUCTION: the target is the complete Paris civil day given by
edition_date, NOT the latest 24 hours and NOT today's news. The exclusive window
end and actual reconstruction time are supplied separately. This instruction
supersedes conflicting recency instructions above. Use public web research now
to reconstruct dated announcements, posts, blog entries and primary publications.
Search within the historical date range and check original publication dates;
search-index dates and undated snippets do not establish historical dates.

Produce zero to six substantive entries for THIS DAY only. Every included entry
must have an established published_date equal to edition_date. Exclude undated
leads and items published on other days; describe exclusions and access problems
in coverage. Do not invent timestamps to fill the archive. Link the original dated
source. Later sources may clarify or correct an earlier claim, but identify them
explicitly as later assessments; do not pretend they were known on the target day.
Keep original publication dates distinct from dates of underlying results. Avoid
repeating earlier supplied entries without a genuine new announcement or correction.
Use partial only when archival coverage is materially limited by a concrete access
failure, interruption, budget limit, or known truncation. An account that was
successfully checked but returned no posts is an empty result, not a coverage gap;
do not use partial for that alone. Use no_news when research was otherwise usable
and found no substantive news. Use failed when research is unusable. No accessible
material is not proof that nothing happened; do not disguise failed research as
no_news. Return only the specified JSON, no internal citation codes.

Research context:
"""
    return ((root / "prompt.md").read_text(encoding="utf-8")
            + prompts.SOCIAL_RESEARCH_INSTRUCTIONS + prompts.RESEARCH_PRIORITY_INSTRUCTIONS + instructions + private_files.dumps(context))


def publish_history_record(root, record):
    """Repair/rebuild from a saved result before considering another model call."""
    edition_files.validate_record(record)
    public = private_files.output_directory(root, private_files.runtime_config(root))
    target = root / "private" / ("edition-" + record["archive"][:-5] + ".json")
    if target.is_symlink():
        raise ValueError("symbolic link not allowed for a historical edition")
    if target.exists():
        if private_files.load(target) != record:
            raise ValueError("Refusing to overwrite a different historical edition")
    else:
        private_files.atomic_write(target, private_files.dumps(record))
    state_path = root / "private/latest.json"
    chosen = record
    if state_path.exists():
        latest = private_files.load(state_path)
        edition_files.validate_record(latest)
        latest_end = datetime.fromisoformat(latest.get("window_end", latest["generated_at"]))
        record_end = datetime.fromisoformat(record["window_end"])
        # A historical backfill must never displace a newer current edition.
        if latest_end >= record_end:
            chosen = latest
    edition_files.render_saved(root, latest_override=chosen)
    # Private state is promoted only after index.html has been rendered successfully.
    private_files.atomic_write(state_path, private_files.dumps(chosen))
    return public


def bootstrap_month(root, max_days=None, now=None):
    """Reconstruct one anchored rolling calendar month; caller holds run.lock.

    One Codex invocation per missing full civil day. Successful JSON records are
    authoritative checkpoints, so even a crash between publication and manifest
    update does not require paying for the same day's research again. A saved
    partial edition counts as a completed attempt, not as exhaustive coverage.
    The explicit bootstrap option is never activated by the ordinary cron run.
    """
    now = now or datetime.now(private_files.PARIS)
    if now.tzinfo is None:
        raise ValueError("A date with a time zone is required")
    now = now.astimezone(private_files.PARIS)
    if max_days is not None and (type(max_days) is not int or not 1 <= max_days <= 31):
        raise ValueError("max_days must be between 1 and 31")
    path = root / "private/bootstrap-month.json"
    if path.is_symlink():
        raise ValueError("symbolic link not allowed: history tracking file")
    if path.exists():
        plan = private_files.load(path)
        if not isinstance(plan, dict) or plan.get("version") != 1:
            raise ValueError("Unrecognized history plan")
        first, stop = date.fromisoformat(plan["start_date"]), date.fromisoformat(plan["end_date_exclusive"])
        if first != edition_files.previous_month(stop) or stop > now.date():
            raise ValueError("Inconsistent bounds in the history plan")
    else:
        stop = now.date()
        first = edition_files.previous_month(stop)
        plan = {"version": 1, "created_at": now.isoformat(), "start_date": first.isoformat(),
                "end_date_exclusive": stop.isoformat(), "completed": {}, "complete": False}
        private_files.atomic_write(path, private_files.dumps(plan))
    # Reconstruct progress from actual saved records, not a possibly stale manifest.
    completed = {}
    plan["completed"] = completed
    total = (stop - first).days
    used = 0
    logging.info("History: %s to %s inclusive (%d days). One Codex call per missing day.",
                 first, stop - timedelta(days=1), total)
    for offset in range(total):
        day = first + timedelta(days=offset)
        archive = edition_files.history_archive(day)
        saved = root / "private" / ("edition-" + archive[:-5] + ".json")
        if saved.is_symlink():
            raise ValueError("symbolic link not allowed in history")
        if saved.exists():
            record = private_files.load(saved)
            edition_files.validate_record(record)
            if record.get("edition_date") != day.isoformat() or record["archive"] != archive:
                raise ValueError("Wrong day in the saved historical archive")
            logging.info("History %s: saved result reused, no Codex call", day)
        elif max_days is not None and used >= max_days:
            # Later saved dates are still counted and restored below.
            continue
        else:
            generated = datetime.now(private_files.PARIS)
            start, end = edition_files.history_window(day)
            prompt = build_history_prompt(root, day, generated)
            config = private_files.runtime_config(root)
            stem = generated.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
            digest = engines.research(root, config, prompt, private_files.logs_directory(root, config) / stem, generated.date())
            used += 1
            # An item of another day, or undated, does not belong to this historical day.
            digest = digests.keep_items(digest, [item for item in digest["items"]
                                                 if item["published_date"] == day.isoformat()],
                                        "not dated on this day")
            record = {"generated_at": generated.isoformat(), "window_start": start.isoformat(),
                      "window_end": end.isoformat(), "edition_date": day.isoformat(),
                      "retrospective": True, "archive": archive, "digest": digest,
                      "code": watch_common.code_version()}
            edition_files.validate_record(record)
        publish_history_record(root, record)
        completed[day.isoformat()] = {"archive": archive, "status": record["digest"]["status"]}
        plan["complete"] = len(completed) == total
        plan["updated_at"] = datetime.now(private_files.PARIS).isoformat()
        private_files.atomic_write(path, private_files.dumps(plan))
        logging.info("History: %d/%d days processed; %s: %s", len(completed), total,
                     day, record["digest"]["status"])
    plan["complete"] = len(completed) == total
    plan["updated_at"] = datetime.now(private_files.PARIS).isoformat()
    private_files.atomic_write(path, private_files.dumps(plan))
    if plan["complete"]:
        logging.info("History complete. Partial coverage remains explicitly flagged.")
    else:
        logging.info("History stopped at the requested cap: %d/%d days processed. "
                     "Run --bootstrap-month again to resume the same dates.", len(completed), total)
    return plan["complete"]
