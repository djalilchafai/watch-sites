"""The X accounts, read through the paid API, within a monthly budget."""
import json
import logging
import os
import re
import stat
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request

import private_files
import source_list


class NoTwitterRedirect(HTTPRedirectHandler):
    """Never forward the bearer token to a redirect target."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def twitter_credentials(path):
    """Read a private token without exposing its contents in exceptions."""
    try:
        if path.is_symlink():
            raise ValueError()
        with path.open('rb') as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077
                    or info.st_uid != os.getuid()):
                raise ValueError()
            raw = stream.read(16385)
        if len(raw) > 16384:
            raise ValueError()
        token = json.loads(raw)['bearer_token']
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9%._~+/=-]{1,8192}', token):
            raise ValueError()
        return token
    except Exception:
        raise ValueError('Twitter credentials: use an owned, regular 0600 JSON file with bearer_token') from None


def collect_twitter(root, start, end):
    """Collect bounded public timelines under the caller's private run lock.

    Reserve worst-case costs before network calls, retaining reservations on
    ambiguous failures. Estimates use $0.005/post and $0.010/user; the console
    spending limit is authoritative. Local periods are UTC calendar months.
    """
    handles = list(dict.fromkeys(source['url'].rsplit('/', 1)[-1]
                   for source in (source_list.source_view(e) for e in source_list.read_sources(root))
                   if source['enabled'] and source['kind'] == 'x'))
    results = {h: {'platform': 'x', 'actor': h, 'status': 'unavailable',
                  'posts': [], 'limitations': 'Direct X collection not configured.'}
               for h in handles}
    credentials = private_files.TWITTER_OPTIONS['credentials']
    if not credentials or not handles:
        return list(results.values())
    token = twitter_credentials(credentials)
    state_path = root / 'private/twitter-state.json'
    if state_path.is_symlink():
        raise ValueError('Twitter state must not be a symlink')
    try:
        state = private_files.load(state_path) if state_path.exists() else {
            'month': '', 'reserved_milliusd': 0, 'accounts': {}, 'rotation': 0}
        if (not isinstance(state, dict) or type(state.get('reserved_milliusd')) is not int
                or state['reserved_milliusd'] < 0 or not isinstance(state.get('accounts'), dict)
                or type(state.get('rotation')) is not int or not isinstance(state.get('month'), str)):
            raise ValueError('unexpected content')
    except (OSError, ValueError) as exc:
        # The budget ledger is unknown: no paid request. The edition goes on without X.
        logging.error('X collection skipped, repair or restore %s: %s', state_path, exc)
        for result in results.values():
            result['limitations'] = 'Direct X collection skipped: the local budget state is unreadable.'
        return list(results.values())
    month = datetime.now(timezone.utc).strftime('%Y-%m')
    if state['month'] != month:
        state['month'], state['reserved_milliusd'] = month, 0
    limit = private_files.TWITTER_OPTIONS['budget_cents'] * 10
    remaining_posts = private_files.TWITTER_OPTIONS['max_posts']
    deadline = time.monotonic() + 60
    opener = build_opener(NoTwitterRedirect())

    def save():
        private_files.atomic_write(state_path, private_files.dumps(state))

    def request(path, params, reserve, resource_list):
        if state['reserved_milliusd'] + reserve > limit:
            raise RuntimeError('local budget')
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        state['reserved_milliusd'] += reserve
        save()  # Crash/network failure cannot erase potential spend.
        req = Request('https://api.x.com/2/' + path + '?' + urlencode(params),
                      headers={'Authorization': 'Bearer ' + token,
                               'Accept': 'application/json', 'User-Agent': 'AIM/1.0'})
        with opener.open(req, timeout=min(10, remaining)) as response:
            raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError()
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError()
        if resource_list and 'data' not in payload and payload.get('meta', {}).get('result_count') != 0:
            raise ValueError()
        data = payload.get('data', [] if resource_list else None)
        if resource_list:
            if not isinstance(data, list) or len(data) * 5 > reserve:
                raise ValueError()
            actual = len(data) * 5
        else:
            if not isinstance(data, dict):
                raise ValueError()
            actual = 10
        state['reserved_milliusd'] -= reserve - actual
        save()
        return payload

    rotation = state['rotation'] % len(handles)
    order = handles[rotation:] + handles[:rotation]
    # Breadth first: the first page (at most 5 posts) of every account, then the
    # later pages with what is left of the run's allowance. Busy accounts thus
    # cannot use it up before quieter ones are read; an empty page costs nothing.
    progress = {}  # handle: [fetch start, next cursor, cursors seen, pages read]

    def read_page(handle):
        nonlocal remaining_posts
        result, account = results[handle], state['accounts'][handle]
        fetch_start, cursor, seen_cursors, pages = progress[handle]
        # Small pages give more accounts a chance under a small budget.
        # X rejects Python's six-digit fractional seconds. Round the
        # API window outward; filter returned posts to the exact window
        # below so rounding neither loses evidence nor adds coverage.
        api_start = fetch_start.astimezone(timezone.utc).replace(microsecond=0)
        api_end = end.astimezone(timezone.utc)
        if api_end.microsecond:
            api_end = api_end.replace(microsecond=0) + timedelta(seconds=1)
        params = {'max_results': 5, 'exclude': 'replies,retweets',
                  'start_time': api_start.isoformat().replace('+00:00', 'Z'),
                  'end_time': api_end.isoformat().replace('+00:00', 'Z'),
                  'post.fields': 'created_at,text,entities,note_post'}
        if cursor:
            params['pagination_token'] = cursor
        remaining_posts -= 5  # Retain the allowance on uncertain failures.
        payload = request('users/' + account['id'] + '/tweets', params, 25, True)
        posts = payload.get('data', [])
        remaining_posts += 5 - len(posts)
        known = {p['url'] for p in account['posts']}
        for post in posts:
            pid = str(post['id'])
            published = datetime.fromisoformat(post['created_at'].replace('Z', '+00:00'))
            note = post.get('note_post') or post.get('note_tweet') or {}
            text = note.get('text') or post['text']
            if (not re.fullmatch(r'[0-9]{1,19}', pid) or published.tzinfo is None
                    or not isinstance(text, str) or len(text) > 10000):
                raise ValueError()
            url = 'https://x.com/' + handle + '/status/' + pid
            if url in known or not start <= published < end:
                continue
            links = []
            entities = note.get('entities') or post.get('entities', {})
            for link in entities.get('urls', [])[:30]:
                try:
                    links.append(private_files.safe_url(link.get('unwound_url') or link.get('expanded_url') or link['url']))
                except (ValueError, KeyError):
                    pass
            item = {'url': url, 'created_at': published.isoformat(),
                    'text': text, 'linked_sources': list(dict.fromkeys(links))}
            account['posts'].append(item)
            result['posts'].append(item)
            known.add(url)
        save()
        if payload.get('errors'):
            raise ValueError()
        cursor = payload.get('meta', {}).get('next_token')
        if not cursor:
            account['ranges'].append([fetch_start.isoformat(), end.isoformat()])
            result['status'] = 'ok'
            save()
            del progress[handle]
            return
        if not isinstance(cursor, str) or cursor in seen_cursors:
            raise ValueError()
        seen_cursors.add(cursor)
        progress[handle] = [fetch_start, cursor, seen_cursors, pages + 1]
        result['status'] = 'partial' if result['posts'] else 'unavailable'
        if pages + 1 >= 3:
            del progress[handle]
            result['limitations'] += ' Pagination or post cap reached; timeline incomplete.'

    def failed(handle, exc, later):
        """Record a failure; True when the whole collection must stop."""
        progress.pop(handle, None)
        result = results[handle]
        result['status'] = 'partial' if result['posts'] else 'unavailable'
        reason = ('HTTP ' + str(exc.code)) if isinstance(exc, HTTPError) else type(exc).__name__
        result['limitations'] += ' Collection stopped (' + reason + '); timeline incomplete.'
        # No response bodies, tokens or upstream exception text in logs/context.
        if isinstance(exc, HTTPError) and exc.code in (401, 402, 403, 429):
            for other in later:
                if other == handle:
                    continue
                if other in progress:  # First page read: only its later pages are missing.
                    del progress[other]
                    results[other]['limitations'] += (' Collection stopped after ' + reason
                                                      + '; timeline incomplete.')
                else:
                    results[other]['limitations'] = 'Collection stopped after ' + reason + '; account not fetched.'
            return True
        return False

    stopped = False
    for position, handle in enumerate(order):
        result = results[handle]
        account = state['accounts'].setdefault(handle, {'posts': [], 'ranges': []})
        # Bound retained posts and complete coverage intervals to the last 40 days.
        cutoff = datetime.now(timezone.utc) - timedelta(days=40)
        retained = [p for p in account['posts']
                    if datetime.fromisoformat(p['created_at']) >= cutoff]
        if len(retained) > 1500:
            account['ranges'] = []  # Evicted evidence cannot support a complete cache hit.
        account['posts'] = retained[-1500:]
        account['ranges'] = [r for r in account['ranges']
                             if datetime.fromisoformat(r[1]) >= cutoff][-80:]
        result['posts'] = [p for p in account['posts']
                           if start <= datetime.fromisoformat(p['created_at']) < end]
        result['limitations'] = ('Replies and reposts excluded; bounded API collection. '
                                 'Cached posts included; API lookup does not verify identity.')
        fetch_start = start
        for lo, hi in sorted(account['ranges']):
            lo, hi = datetime.fromisoformat(lo), datetime.fromisoformat(hi)
            if lo <= fetch_start < hi:
                fetch_start = hi
        if fetch_start >= end:
            result['status'] = 'ok'
            result['limitations'] += ' Entire requested window served from cache.'
            continue
        result['status'] = 'partial' if result['posts'] else 'unavailable'
        if remaining_posts < 5 or time.monotonic() >= deadline:
            result['limitations'] += ' Per-run post or time budget exhausted.'
            continue
        if state['reserved_milliusd'] + 25 + (0 if account.get('id') else 10) > limit:
            result['limitations'] += ' Local monthly budget exhausted.'
            continue
        # Next run starts after the last account attempted, avoiding starvation.
        state['rotation'] = (rotation + position + 1) % len(handles)
        save()
        try:
            if not account.get('id'):
                payload = request('users/by/username/' + handle, {}, 10, False)
                user = payload['data']
                if (payload.get('errors') or not re.fullmatch(r'[0-9]{1,19}', str(user.get('id', '')))
                        or user.get('username', '').lower() != handle.lower()):
                    raise ValueError()
                account['id'] = user['id']
                save()
            progress[handle] = [fetch_start, None, set(), 0]
            read_page(handle)
        except Exception as exc:
            if failed(handle, exc, order[position + 1:]):
                stopped = True
                break
    # Later pages, a round at a time, with what is left of the allowance.
    while progress and not stopped and remaining_posts >= 5 and time.monotonic() < deadline:
        for handle in [h for h in order if h in progress]:
            if remaining_posts < 5 or time.monotonic() >= deadline:
                break
            try:
                read_page(handle)
            except Exception as exc:
                if failed(handle, exc, [h for h in order if h in progress]):
                    stopped = True
                    break
    for handle in progress:
        results[handle]['limitations'] += ' Pagination or post cap reached; timeline incomplete.'
    save()
    return list(results.values())
