"""The Mastodon accounts, read through the public API."""
import html
import json
import re
import time
from datetime import datetime
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import private_files
import source_list

MASTODON_HANDLE = re.compile(
    r'(?<![A-Za-z0-9_@.-])@([A-Za-z0-9_]{1,30})@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)')
# A profile address, as normalize_source_address detects Mastodon.
MASTODON_PROFILE = re.compile(r'https://([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)/@([A-Za-z0-9_]{1,30})/?(?=[\s;,)]|$)')


def mastodon_accounts(root):
    """(user, server) of the enabled Mastodon sources, including @user@server in legacy entries."""
    accounts = []
    for entry in source_list.read_sources(root):
        source = source_list.source_view(entry)
        if not source['enabled']:
            continue
        query = source.get('query', '')
        candidates = MASTODON_HANDLE.findall(query)
        candidates += [(user, server) for server, user in MASTODON_PROFILE.findall(query)]
        if source['kind'] == 'mastodon':
            match = re.fullmatch(r'https://([^/]+)/@([A-Za-z0-9_]{1,30})/?', source['url'])
            if match:
                candidates.insert(0, (match[2], match[1]))
        for user, server in candidates:
            account = (user.lower(), server.lower())
            if account not in accounts:
                accounts.append(account)
    return accounts


def mastodon_get(server, path, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError('collection budget exhausted')
    request = Request('https://' + server + path, headers={'Accept': 'application/json',
                                                           'User-Agent': 'AIM/1.0'})
    with urlopen(request, timeout=min(10, remaining)) as response:
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError('API response too large')
    return json.loads(data)


def mastodon_text(content):
    """Plain text of a post's HTML."""
    text = re.sub(r'<br\s*/?>|</p>', '\n', content, flags=re.I)
    return html.unescape(re.sub(r'<[^>]*>', '', text)).strip()


def collect_mastodon(root, start, end):
    """Bound public Mastodon API reads; failures become evidence of coverage gaps.

    Many Mastodon pages need JavaScript; the server's public API does not."""
    results = []
    deadline = time.monotonic() + 60
    for index, (user, server) in enumerate(mastodon_accounts(root)):
        result = {'network': 'mastodon', 'actor': user + '@' + server, 'status': 'partial',
                  'posts': [], 'limitations': 'Replies and boosts excluded; at most 120 posts checked.'}
        results.append(result)
        if index >= 10 or time.monotonic() >= deadline:
            result['status'] = 'unavailable'
            result['limitations'] = 'Collection budget exhausted (10 accounts / 60 seconds).'
            continue
        try:
            private_files.safe_url('https://' + server + '/')
            account = mastodon_get(server, '/api/v1/accounts/lookup?' + urlencode({'acct': user}), deadline)
            if not isinstance(account, dict) or not re.fullmatch(r'[0-9]{1,30}', str(account.get('id'))):
                raise ValueError('Invalid account')
            params = {'exclude_replies': 'true', 'exclude_reblogs': 'true', 'limit': 40}
            for page in range(3):
                statuses = mastodon_get(server, '/api/v1/accounts/' + str(account['id']) + '/statuses?'
                                        + urlencode(params), deadline)
                if not isinstance(statuses, list):
                    raise ValueError('Invalid statuses response')
                oldest = None
                for status in statuses:
                    published = datetime.fromisoformat(status['created_at'].replace('Z', '+00:00'))
                    if published.tzinfo is None:
                        raise ValueError('Post date lacks timezone')
                    oldest = published if oldest is None else min(oldest, published)
                    if not start <= published < end:
                        continue
                    url = private_files.safe_url(status['url'])
                    if urlsplit(url).hostname != server:
                        raise ValueError('Post outside its server')
                    if not isinstance(status['content'], str) or len(status['content']) > 100_000:
                        raise ValueError('Invalid post text')
                    links = []
                    candidates = re.findall(r'href="([^"]+)"', status['content'])
                    if isinstance(status.get('card'), dict) and status['card'].get('url'):
                        candidates.append(status['card']['url'])
                    for candidate in candidates[:100]:
                        try:
                            link = private_files.safe_url(html.unescape(candidate))
                        except ValueError:
                            continue
                        if urlsplit(link).hostname != server:  # Not mentions or hashtags.
                            links.append(link)
                    result['posts'].append({
                        'url': url, 'created_at': published.isoformat(),
                        'text': mastodon_text(status['content'])[:10000],
                        'linked_sources': list(dict.fromkeys(links))[:30],
                    })
                # The timeline runs from the newest post: stop once past the window.
                if not statuses or oldest < start:
                    result['status'] = 'ok'
                    break
                last = str(statuses[-1]['id'])
                if not re.fullmatch(r'[0-9]{1,30}', last):
                    raise ValueError('Invalid pagination identifier')
                params['max_id'] = last
            if result['status'] == 'partial':
                result['limitations'] += ' Pagination or time budget reached; historical coverage may be incomplete.'
        except Exception as exc:
            # No exception text: upstream errors can contain arbitrary response data.
            result['status'] = 'partial' if result['posts'] else 'unavailable'
            result['limitations'] += ' Collection failed (' + type(exc).__name__ + ').'
    return results
