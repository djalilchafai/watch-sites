"""The GitHub organizations of the labs, read through the public API."""
import json
import re
import time
from datetime import datetime, timedelta
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import private_files
import source_list
import watch_common

GITHUB_LOOKBACK = timedelta(hours=48)
GITHUB_EVENT_PAGES = 3  # GitHub serves at most 300 events.
MAX_GITHUB_ORGS = 30


def github_orgs(root):
    """The organizations of the priority labs, then those of the sources, in this order, which is
    the priority: when GitHub's limit is reached, the last ones are skipped (no rotation).

    A disabled organization entry in the sources removes a lab's organization."""
    orgs = {org: True for _, _, org in source_list.PRIORITY_RESEARCH_CHANNELS.values() if org}
    for entry in source_list.read_sources(root):
        source = source_list.source_view(entry)
        if source['kind'] == 'github':
            match = re.fullmatch(r'https?://(?:www\.)?github\.com/([a-z0-9][a-z0-9-]{0,38})/?',
                                 source['url'], re.I)
            if match:
                orgs[match[1].lower()] = source['enabled']
    return [org for org, enabled in orgs.items() if enabled]


def github_get(url, timeout):
    """One public GitHub API page: its entries and whether a next page exists."""
    request = watch_common.github_authorize(
        Request(url, headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'AIM/1.0'}))
    with urlopen(request, timeout=timeout) as response:
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError('response too large')
        entries = json.loads(raw)
        has_next = 'rel="next"' in response.headers.get('Link', '')
    if not isinstance(entries, list):
        raise ValueError('expected a list')
    return entries, has_next


def collect_github(root, start, end):
    """Use GitHub's bounded, public organization event feeds: new repositories and releases.
    Returns the leads, the gaps and (organizations configured, organizations not checked).

    One request per quiet organization. Without a token, GitHub allows 60 requests an hour for the
    whole machine (watch_common.github_token)."""
    orgs = github_orgs(root)
    leads, gaps = [], []
    missing = []
    deadline = time.monotonic() + 90
    for position, org in enumerate(orgs[:MAX_GITHUB_ORGS]):
        before = len(gaps)
        try:
            for feed, params, pages in (('events', 'per_page=100', GITHUB_EVENT_PAGES),):
                try:
                    for page in range(1, pages + 1):
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            gaps.append(f'GitHub {org} {feed} check skipped after the collection time limit.')
                            break
                        entries, has_next = github_get(
                            f'https://api.github.com/orgs/{org}/{feed}?{params}&page={page}', min(5, remaining))
                        for entry in entries:
                            lead = github_lead(org, feed, entry, start, end)
                            if lead:
                                leads.append(lead)
                        if not entries or not has_next or min(
                                datetime.fromisoformat(e['created_at'].replace('Z', '+00:00'))
                                for e in entries) < start:
                            break
                        if page == pages:
                            gaps.append(f'GitHub {org} {feed} results reached the {100 * pages}-entry limit.')
                except HTTPError as exc:
                    if exc.code in (403, 429):
                        raise
                    gaps.append(f'GitHub {org} {feed} request returned HTTP {exc.code}.')
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    gaps.append(f'GitHub {org} {feed} could not be fully checked.')
            if len(gaps) > before:
                missing.append(org)
        except HTTPError:
            rest = orgs[position:MAX_GITHUB_ORGS]
            missing += rest
            gaps.append('GitHub API rate limit reached; %d of %d organizations not checked: %s.'
                        % (len(rest), len(orgs), ', '.join(rest)))
            break
    if len(orgs) > MAX_GITHUB_ORGS:
        gaps.append(f'GitHub collection reached the {MAX_GITHUB_ORGS}-organization limit.')
    missing += orgs[MAX_GITHUB_ORGS:]
    return leads, gaps, (len(orgs), missing)


def github_lead(org, feed, entry, start, end):
    """A new public repository or a published release within the window, or None."""
    timestamp = datetime.fromisoformat(entry['created_at'].replace('Z', '+00:00'))
    if not start <= timestamp <= end:
        return None
    if entry.get('type') == 'CreateEvent' and entry['payload'].get('ref_type') == 'repository':
        name = entry['repo']['name']
        link = 'https://github.com/' + name
        description = entry['payload'].get('description') or ''
        kind = 'Newly created public repository'
    elif entry.get('type') == 'ReleaseEvent' and entry['payload']['action'] == 'published':
        release = entry['payload']['release']
        name, link = entry['repo']['name'], release['html_url']
        description = release.get('name') or release['tag_name']
        kind = 'Published GitHub release'
    else:
        return None
    base = 'https://github.com/' + name.lower()
    if (not name.lower().startswith(org + '/') or
            (link.lower() != base and not link.lower().startswith(base + '/'))):
        raise ValueError('unexpected GitHub source link')
    private_files.safe_url(link)
    return {'url': link, 'text': f'{kind} {name} ({timestamp.isoformat()}). ' + description[:500],
            'observed_at': end.isoformat(), 'origin': 'github'}
