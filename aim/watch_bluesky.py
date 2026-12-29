"""The Bluesky accounts, read through the public API."""
import json
import re
import time
from datetime import datetime
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import private_files
import source_list


def collect_bluesky(root, start, end):
    """Bound public feed reads; failures become evidence of coverage gaps."""
    actors = []
    for entry in source_list.read_sources(root):
        source = source_list.source_view(entry)
        if not source['enabled']:
            continue
        candidates = [source['url']] if source['kind'] == 'bluesky' else []
        candidates += re.findall(
            r'https://bsky\.app/profile/[A-Za-z0-9.:-]+|(?<![A-Za-z0-9_@.-])@[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+',
            source.get('query', ''))
        for candidate in candidates:
            actor = candidate.rsplit('/', 1)[-1].lstrip('@')
            if actor not in actors:
                actors.append(actor)
    results = []
    deadline = time.monotonic() + 60
    for index, actor in enumerate(actors):
        result = {'network': 'bluesky', 'actor': actor, 'status': 'partial', 'posts': [],
                  'limitations': 'Replies and reposts excluded; at most 300 posts checked.'}
        results.append(result)
        if index >= 10 or time.monotonic() >= deadline:
            result['status'] = 'unavailable'
            result['limitations'] = 'Collection budget exhausted (10 accounts / 60 seconds).'
            continue
        try:
            cursor = None
            seen = set()
            for page in range(3):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                params = {'actor': actor, 'limit': 100, 'filter': 'posts_no_replies',
                          'includePins': 'false'}
                if cursor:
                    params['cursor'] = cursor
                url = 'https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?' + urlencode(params)
                request = Request(url, headers={'Accept': 'application/json',
                                               'User-Agent': 'AIM/1.0'})
                with urlopen(request, timeout=min(10, remaining)) as response:
                    data = response.read(2_000_001)
                if len(data) > 2_000_000:
                    raise ValueError('API response too large')
                payload = json.loads(data)
                feed = payload['feed']
                if not isinstance(feed, list):
                    raise ValueError('Invalid feed response')
                newest = None
                for item in feed:
                    if 'reason' in item:  # Repost timestamp is not the publication date.
                        continue
                    post = item['post']
                    record = post['record']
                    published = datetime.fromisoformat(record['createdAt'].replace('Z', '+00:00'))
                    if published.tzinfo is None:
                        raise ValueError('Post date lacks timezone')
                    uri = post['uri']
                    match = re.fullmatch(r'at://(did:[A-Za-z0-9:._%-]+)/app\.bsky\.feed\.post/([A-Za-z0-9]+)', uri)
                    if not match:
                        raise ValueError('Invalid post URI')
                    newest = published if newest is None else max(newest, published)
                    if start <= published < end and uri not in seen:
                        text = record['text']
                        if not isinstance(text, str) or len(text) > 10000:
                            raise ValueError('Invalid post text')
                        links = []
                        for facet in record.get('facets', [])[:100]:
                            for feature in facet.get('features', [])[:10]:
                                if feature.get('$type') == 'app.bsky.richtext.facet#link':
                                    try:
                                        links.append(private_files.safe_url(feature['uri']))
                                    except (ValueError, KeyError):
                                        pass
                        external = record.get('embed', {}).get('external', {})
                        if external.get('uri'):
                            try:
                                links.append(private_files.safe_url(external['uri']))
                            except ValueError:
                                pass
                        seen.add(uri)
                        result['posts'].append({
                            'url': 'https://bsky.app/profile/' + match[1] + '/post/' + match[2],
                            'created_at': published.isoformat(),
                            'text': text,
                            'linked_sources': list(dict.fromkeys(links))[:30],
                        })
                # Do not assume strict ordering, but stop after a page entirely
                # older than the window.
                next_cursor = payload.get('cursor')
                if not next_cursor or (newest is not None and newest < start):
                    result['status'] = 'ok'
                    break
                if not isinstance(next_cursor, str) or next_cursor == cursor:
                    raise ValueError('Invalid pagination cursor')
                cursor = next_cursor
            if result['status'] == 'partial':
                result['limitations'] += ' Pagination or time budget reached; historical coverage may be incomplete.'
        except Exception as exc:
            # No exception text: upstream errors can contain arbitrary response data.
            result['status'] = 'partial' if result['posts'] else 'unavailable'
            result['limitations'] += ' Collection failed (' + type(exc).__name__ + ').'
    return results
