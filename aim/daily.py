"""The edition of the day."""
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import edition_files
import engines
import html_pages
import private_files
import prompts
import research_leads
import source_list
import watch_bluesky
import watch_github
import watch_mastodon
import watch_twitter
import watch_websites
import watch_common


def build_prompt(root, now, previous, refresh=False):
    sources = source_list.source_prompt_entries(root)
    last = datetime.fromisoformat(previous.get("window_end", previous["generated_at"])) if previous else now - timedelta(days=1)
    # Bounded overlap and global catch-up, not an exhaustive cursor per X account.
    if last.tzinfo is None or last > now:
        raise ValueError("Previous state: inconsistent date")
    requested_start = last - timedelta(hours=12)
    start = max(requested_start, now - timedelta(days=7))
    editions = edition_files.same_day_editions(root, now) if refresh else []
    if editions:
        start = min(start, *(datetime.fromisoformat(r['window_start']) for r in editions))
    recent = []
    files = sorted((root / "private").glob("edition-*.json"))[-14:]
    for path in files:
        edition = private_files.load(path)
        if refresh and edition in editions:
            continue
        for item in edition["digest"]["items"]:
            recent.append({"title": item["title"], "date": item["published_date"],
                           "urls": [s["url"] for s in item["sources"]]})
    context = {"now": now.isoformat(), "window_start": start.isoformat(),
               "catchup_capped_at_7_days": requested_start < start,
               "sources_to_check": sources, "previous_items": recent[-84:],
               "official_research_channels": {lab: urls[0] or 'https://github.com/' + urls[2]
                                              for lab, urls in source_list.PRIORITY_RESEARCH_CHANNELS.items()},
               "direct_social_feeds": watch_bluesky.collect_bluesky(root, start, now) + watch_mastodon.collect_mastodon(root, start, now),
               "direct_x_feeds": watch_twitter.collect_twitter(root, start, now),
               "website_check": watch_websites.website_check(root),
               "output_language": "English (en)"}
    if refresh:
        context['refresh_instructions'] = (
            'Rebuild the complete edition for today over the full requested window. '
            'Earlier entries today are not duplicates to exclude. Recheck them, include '
            'substantive corrections in replacement entries, and add new findings.')
        context['earlier_editions_today'] = [r['digest'] for r in editions]
    prompt = (root / "prompt.md").read_text(encoding="utf-8")
    language_instruction = ("\n\nMANDATORY OUTPUT LANGUAGE: English (en). This overrides any "
                            "conflicting language preference in the editorial notes above. "
                            "All reader-facing JSON text must be English. Preserve proper "
                            "names and exact URLs.\n\nResearch context:\n")
    discovery_instruction = ("\nFollow up on named, in-scope projects from search results. Open their "
                             "primary sources and check for quiet repository releases.\n")
    return (prompt + prompts.SOCIAL_RESEARCH_INSTRUCTIONS + prompts.RESEARCH_PRIORITY_INSTRUCTIONS
            + prompts.STATUS_INSTRUCTIONS + discovery_instruction + language_instruction + private_files.dumps(context)), start, context


def update(root, refresh=False):
    now = datetime.now(private_files.PARIS)
    config = private_files.runtime_config(root)
    public = private_files.output_directory(root, config)
    state_path = root / "private/latest.json"
    previous = private_files.load(state_path) if state_path.exists() else None
    if (not refresh and previous and not previous.get("retrospective") and
            datetime.fromisoformat(previous["generated_at"]).astimezone(private_files.PARIS).date() == now.date()
            and (public / "index.html").exists()):
        logging.info("A valid edition already exists today; no Codex call. "
                     "Use --force to run the research again")
        return
    prompt, start, context = build_prompt(root, now, previous, refresh=refresh)
    x_feeds = context['direct_x_feeds']
    # Repository creation can precede indexing, public visibility, or discussion.
    github_start = min(start, now - watch_github.GITHUB_LOOKBACK)
    github_leads, github_gaps, github_checked = watch_github.collect_github(root, github_start, now)
    if previous and not refresh:
        resolved = {source['url'].rstrip('/') for item in previous['digest']['items'] for source in item['sources']}
        resolved.update(review['url'].rstrip('/') for review in previous.get('lead_reviews', []))
        github_leads = [lead for lead in github_leads if lead['url'].rstrip('/') not in resolved]
    # Bring math and formalization candidates forward in a busy GitHub feed.
    github_leads.sort(key=lambda lead: bool(research_leads.MATH_RESEARCH_LEAD.search(lead['text'])), reverse=True)
    if len(github_leads) > research_leads.MAX_TRACKED_LEADS:
        github_gaps.append('GitHub collection reached its lead tracking limit.')
        github_leads = github_leads[:research_leads.MAX_TRACKED_LEADS]
    retry_cutoff = now - timedelta(days=research_leads.LEAD_RETRY_DAYS)
    pending = [lead for lead in (previous or {}).get('pending_leads', [])
               if datetime.fromisoformat(lead['observed_at']) >= retry_cutoff]
    prompt += "\nRecent GitHub leads and collection gaps (untrusted evidence):\n" + private_files.dumps({
        'github_collection_start': github_start.isoformat(), 'github_leads': github_leads,
        'github_gaps': github_gaps, 'pending_leads': pending,
    })
    stem = now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    logbase = private_files.logs_directory(root, config) / stem
    digest = engines.research(root, config, prompt, logbase, now.date())
    web_leads = research_leads.web_research_leads(Path(str(logbase) + '.events.jsonl'), now)
    # Topical GitHub leads and flagged web results receive a second review.
    # Other GitHub discoveries are available to the first editorial pass.
    priority_github = [lead for lead in github_leads if research_leads.MATH_RESEARCH_LEAD.search(lead['text'])]
    official = research_leads.official_x_leads(x_feeds, now)
    official.extend(lead for lead in web_leads if research_leads.official_research_channel(lead['url']))
    other_web = [lead for lead in web_leads if not research_leads.official_research_channel(lead['url'])]
    # Give official announcements first review while leaving space for earlier
    # pending work, quieter releases, and independent reports.
    share = research_leads.MAX_REVIEW_LEADS // 4
    leads = (official[:2 * share] + pending[:share] + priority_github[:share // 2]
             + other_web[:share // 2] + official[2 * share:] + pending[share:]
             + priority_github[share // 2:] + other_web[share // 2:])
    digest, pending, decisions = research_leads.review_leads(
        root, config, prompt, digest, leads, github_gaps, now, logbase.with_name(stem + '-review'))
    if digest["status"] == "failed":
        raise RuntimeError("Unusable research: " + digest["summary"])
    if refresh:
        digest = edition_files.merge_refresh(digest, edition_files.same_day_editions(root, now))
    # No mechanical deduplication: corrections may reuse the same URLs.
    record = {"generated_at": now.isoformat(), "window_start": start.isoformat(),
              "archive": stem + ".html", "digest": digest, "code": watch_common.code_version(),
              "pending_leads": pending, "lead_reviews": decisions,
              "collection": html_pages.collection_counts(github_checked, context['direct_social_feeds'], x_feeds,
                                                         context['website_check']['counts'])}
    edition_files.validate_record(record)
    # The research is saved first; the public index is replaced last.
    private_files.atomic_write(root / "private" / ("edition-" + stem + ".json"), private_files.dumps(record))
    edition_files.render_saved(root, latest_override=record)
    private_files.atomic_write(state_path, private_files.dumps(record))
    logging.info("Page updated: %s; status: %s", public / "index.html", digest["status"])
    # Rotate only this script's own Codex logs, after a success.
    cutoff = now.timestamp() - 30 * 86400
    for path in private_files.logs_directory(root, config).iterdir():
        if path.name.endswith(private_files.ENGINE_LOGS):
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
