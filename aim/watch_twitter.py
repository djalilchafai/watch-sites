"""The X accounts, read through the paid API, within a monthly budget."""
import json
import logging
import os
import re
import stat
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request

import private_files
import source_list


# Prices, in thousandths of a dollar: $0.005 a post read, $0.010 an account looked up.
# These are estimates: the spending limit set in the console of X is authoritative.
POST_COST = 5
USER_COST = 10
POSTS_PER_PAGE = 5  # Small pages give more accounts a chance under a small budget.
PAGE_COST = POSTS_PER_PAGE * POST_COST
MAX_PAGES = 3  # of an account, in a run
RUN_SECONDS = 60
REQUEST_SECONDS = 10
RESPONSE_BYTES = 2_000_000
# What is kept of an account, to never pay twice for the same posts.
KEPT_DAYS = 40
KEPT_POSTS = 1500
KEPT_RANGES = 80
# Refused by X (token, payment, rate): asking for the other accounts would be useless.
STOPPING_CODES = (401, 402, 403, 429)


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


def followed_handles(root):
    sources = [source_list.source_view(entry) for entry in source_list.read_sources(root)]
    return list(dict.fromkeys(source['url'].rsplit('/', 1)[-1] for source in sources
                              if source['enabled'] and source['kind'] == 'x'))


def load_state(path):
    """The ledger of the month and the posts already paid for."""
    if not path.exists():
        return {'month': '', 'reserved_milliusd': 0, 'accounts': {}, 'rotation': 0}
    state = private_files.load(path)
    if (not isinstance(state, dict) or type(state.get('reserved_milliusd')) is not int
            or state['reserved_milliusd'] < 0 or not isinstance(state.get('accounts'), dict)
            or type(state.get('rotation')) is not int or not isinstance(state.get('month'), str)):
        raise ValueError('unexpected content')
    return state


class PaidApi:
    """The API of X, within the budget of the month (UTC) and the time of a run.

    The most that a request can cost is reserved, and saved, before it is sent; the
    difference is given back once the answer is read. After a failure the whole
    reservation stays: nobody knows what X has charged."""

    def __init__(self, token, state, save):
        self.token, self.state, self.save = token, state, save
        month = datetime.now(timezone.utc).strftime('%Y-%m')
        if state['month'] != month:
            state['month'], state['reserved_milliusd'] = month, 0
        self.limit = private_files.TWITTER_OPTIONS['budget_cents'] * 10
        self.deadline = time.monotonic() + RUN_SECONDS
        self.opener = build_opener(NoTwitterRedirect())

    def can_pay(self, cost):
        return self.state['reserved_milliusd'] + cost <= self.limit

    def out_of_time(self):
        return time.monotonic() >= self.deadline

    def request(self, path, params, reserve):
        """The JSON object of an answer; its caller gives back what was not spent."""
        if not self.can_pay(reserve):
            raise RuntimeError('local budget')
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        self.state['reserved_milliusd'] += reserve
        self.save()  # Crash/network failure cannot erase potential spend.
        req = Request('https://api.x.com/2/' + path + '?' + urlencode(params),
                      headers={'Authorization': 'Bearer ' + self.token,
                               'Accept': 'application/json', 'User-Agent': 'AIM/1.0'})
        with self.opener.open(req, timeout=min(REQUEST_SECONDS, remaining)) as response:
            raw = response.read(RESPONSE_BYTES + 1)
        if len(raw) > RESPONSE_BYTES:
            raise ValueError()
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError()
        return payload

    def spent(self, reserve, actual):
        self.state['reserved_milliusd'] -= reserve - actual
        self.save()

    def user_id(self, handle):
        payload = self.request('users/by/username/' + handle, {}, USER_COST)
        user = payload.get('data')
        if not isinstance(user, dict):
            raise ValueError()
        self.spent(USER_COST, USER_COST)
        if (payload.get('errors') or not re.fullmatch(r'[0-9]{1,19}', str(user.get('id', '')))
                or user.get('username', '').lower() != handle.lower()):
            raise ValueError()
        return user['id']

    def posts_page(self, user_id, start, end, cursor):
        """A page of posts, latest first: the whole answer, its posts under 'data'."""
        params = {'max_results': POSTS_PER_PAGE, 'exclude': 'replies,retweets',
                  'start_time': api_time(start), 'end_time': api_time(end, up=True),
                  'post.fields': 'created_at,text,entities,note_post'}
        if cursor:
            params['pagination_token'] = cursor
        payload = self.request('users/' + user_id + '/tweets', params, PAGE_COST)
        if 'data' not in payload and payload.get('meta', {}).get('result_count') != 0:
            raise ValueError()
        posts = payload.setdefault('data', [])
        if not isinstance(posts, list) or len(posts) > POSTS_PER_PAGE:
            raise ValueError()
        self.spent(PAGE_COST, len(posts) * POST_COST)
        return payload


def api_time(moment, up=False):
    """Whole seconds: X rejects Python's six-digit fractions. The window is rounded outward,
    and the posts are then filtered on the exact one: nothing is lost nor added."""
    moment = moment.astimezone(timezone.utc)
    if up and moment.microsecond:
        moment += timedelta(seconds=1)
    return moment.replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def long_form(post):
    """The full text of a long post, with its own links; {} for a short one."""
    return post.get('note_post') or post.get('note_tweet') or {}


def read_post(handle, post):
    """The address, date and text of a post."""
    number = str(post['id'])
    published = datetime.fromisoformat(post['created_at'].replace('Z', '+00:00'))
    text = long_form(post).get('text') or post['text']
    if (not re.fullmatch(r'[0-9]{1,19}', number) or published.tzinfo is None
            or not isinstance(text, str) or len(text) > 10000):
        raise ValueError()
    return 'https://x.com/' + handle + '/status/' + number, published, text


def linked_sources(post):
    links = []
    entities = long_form(post).get('entities') or post.get('entities', {})
    for link in entities.get('urls', [])[:30]:
        try:
            links.append(private_files.safe_url(link.get('unwound_url') or link.get('expanded_url') or link['url']))
        except (ValueError, KeyError):
            pass
    return list(dict.fromkeys(links))


def drop_old(account):
    """Bound what is kept of an account: its posts, and the ranges of time read completely."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=KEPT_DAYS)
    recent = [post for post in account['posts'] if datetime.fromisoformat(post['created_at']) >= cutoff]
    if len(recent) > KEPT_POSTS:
        account['ranges'] = []  # Evicted evidence cannot support a complete cache hit.
    account['posts'] = recent[-KEPT_POSTS:]
    account['ranges'] = [r for r in account['ranges'] if datetime.fromisoformat(r[1]) >= cutoff][-KEPT_RANGES:]


def first_unread(account, start):
    """Where to start reading: after the ranges already read that cover start."""
    for low, high in sorted(account['ranges']):
        low, high = datetime.fromisoformat(low), datetime.fromisoformat(high)
        if low <= start < high:
            start = high
    return start


@dataclass
class Timeline:
    """An account being read, page after page."""
    start: datetime
    cursor: str = ''
    seen_cursors: set = field(default_factory=set)
    pages: int = 0


class Collection:
    """A run over the followed accounts, for the posts from start to end.

    Breadth first: the first page of every account, then the later pages with what is
    left of the allowance of the run. Busy accounts thus cannot use it up before quieter
    ones are read; an empty page costs nothing."""

    def __init__(self, api, results, start, end):
        self.api, self.state, self.save = api, api.state, api.save
        self.results = results
        self.start, self.end = start, end
        self.remaining_posts = private_files.TWITTER_OPTIONS['max_posts']
        self.unfinished = {}  # handle: Timeline

    def run(self):
        handles = list(self.results)
        first = self.state['rotation'] % len(handles)
        order = handles[first:] + handles[:first]
        if self.read_first_pages(order, handles):
            self.read_later_pages(order)
        for handle in self.unfinished:
            self.note(handle, ' Pagination or post cap reached; timeline incomplete.')
        self.save()

    def note(self, handle, limitation):
        self.results[handle]['limitations'] += limitation

    def set_incomplete(self, handle):
        result = self.results[handle]
        result['status'] = 'partial' if result['posts'] else 'unavailable'

    def exhausted(self):
        return self.remaining_posts < POSTS_PER_PAGE or self.api.out_of_time()

    def read_first_pages(self, order, handles):
        """False when X refuses to go on."""
        for position, handle in enumerate(order):
            account = self.state['accounts'].setdefault(handle, {'posts': [], 'ranges': []})
            start = self.use_cache(handle, account)
            if start >= self.end:
                self.results[handle]['status'] = 'ok'
                self.note(handle, ' Entire requested window served from cache.')
                continue
            self.set_incomplete(handle)
            if self.exhausted():
                self.note(handle, ' Per-run post or time budget exhausted.')
                continue
            if not self.api.can_pay(PAGE_COST + (0 if account.get('id') else USER_COST)):
                self.note(handle, ' Local monthly budget exhausted.')
                continue
            # Next run starts after the last account attempted, avoiding starvation.
            self.state['rotation'] = (handles.index(handle) + 1) % len(handles)
            self.save()
            try:
                if not account.get('id'):
                    account['id'] = self.api.user_id(handle)
                    self.save()
                self.unfinished[handle] = Timeline(start)
                self.read_page(handle)
            except Exception as exc:
                if self.failed(handle, exc, order[position + 1:]):
                    return False
        return True

    def read_later_pages(self, order):
        """A page of each unfinished account at a time, while the allowance lasts."""
        while self.unfinished:
            for handle in [h for h in order if h in self.unfinished]:
                if self.exhausted():
                    return
                try:
                    self.read_page(handle)
                except Exception as exc:
                    if self.failed(handle, exc, [h for h in order if h in self.unfinished]):
                        return

    def use_cache(self, handle, account):
        """Start the result with the posts already paid for; return where to start reading."""
        drop_old(account)
        result = self.results[handle]
        result['posts'] = [post for post in account['posts']
                           if self.start <= datetime.fromisoformat(post['created_at']) < self.end]
        result['limitations'] = ('Replies and reposts excluded; bounded API collection. '
                                 'Cached posts included; API lookup does not verify identity.')
        return first_unread(account, self.start)

    def read_page(self, handle):
        account, timeline = self.state['accounts'][handle], self.unfinished[handle]
        self.remaining_posts -= POSTS_PER_PAGE  # Retain the allowance on uncertain failures.
        payload = self.api.posts_page(account['id'], timeline.start, self.end, timeline.cursor)
        self.remaining_posts += POSTS_PER_PAGE - len(payload['data'])
        self.keep_posts(handle, account, payload['data'])
        self.save()
        if payload.get('errors'):
            raise ValueError()
        cursor = payload.get('meta', {}).get('next_token')
        if not cursor:  # Read to the end.
            account['ranges'].append([timeline.start.isoformat(), self.end.isoformat()])
            self.results[handle]['status'] = 'ok'
            self.save()
            del self.unfinished[handle]
            return
        if not isinstance(cursor, str) or cursor in timeline.seen_cursors:
            raise ValueError()
        timeline.seen_cursors.add(cursor)
        timeline.cursor = cursor
        timeline.pages += 1
        self.set_incomplete(handle)
        if timeline.pages >= MAX_PAGES:
            del self.unfinished[handle]
            self.note(handle, ' Pagination or post cap reached; timeline incomplete.')

    def keep_posts(self, handle, account, posts):
        """Add the new posts of the window to the cache and to the result."""
        known = {post['url'] for post in account['posts']}
        for post in posts:
            url, published, text = read_post(handle, post)
            if url in known or not self.start <= published < self.end:
                continue
            item = {'url': url, 'created_at': published.isoformat(),
                    'text': text, 'linked_sources': linked_sources(post)}
            account['posts'].append(item)
            self.results[handle]['posts'].append(item)
            known.add(url)

    def failed(self, handle, exc, later):
        """Record a failure, without anything from the answer, the token or the text of the
        exception. True when the whole collection must stop: the later accounts say why."""
        self.unfinished.pop(handle, None)
        self.set_incomplete(handle)
        refused = isinstance(exc, HTTPError)
        reason = 'HTTP ' + str(exc.code) if refused else type(exc).__name__
        self.note(handle, ' Collection stopped (' + reason + '); timeline incomplete.')
        if not refused or exc.code not in STOPPING_CODES:
            return False
        for other in later:
            if other == handle:
                continue
            if other in self.unfinished:  # First page read: only its later pages are missing.
                del self.unfinished[other]
                self.note(other, ' Collection stopped after ' + reason + '; timeline incomplete.')
            else:
                self.results[other]['limitations'] = 'Collection stopped after ' + reason + '; account not fetched.'
        return True


def collect_twitter(root, start, end):
    """The posts of the followed accounts from start to end, under the caller's run lock."""
    results = {handle: {'platform': 'x', 'actor': handle, 'status': 'unavailable',
                        'posts': [], 'limitations': 'Direct X collection not configured.'}
               for handle in followed_handles(root)}
    credentials = private_files.TWITTER_OPTIONS['credentials']
    if not credentials or not results:
        return list(results.values())
    token = twitter_credentials(credentials)
    state_path = root / 'private/twitter-state.json'
    if state_path.is_symlink():
        raise ValueError('Twitter state must not be a symlink')
    try:
        state = load_state(state_path)
    except (OSError, ValueError) as exc:
        # The budget ledger is unknown: no paid request. The edition goes on without X.
        logging.error('X collection skipped, repair or restore %s: %s', state_path, exc)
        for result in results.values():
            result['limitations'] = 'Direct X collection skipped: the local budget state is unreadable.'
        return list(results.values())

    def save():
        private_files.atomic_write(state_path, private_files.dumps(state))

    Collection(PaidApi(token, state, save), results, start, end).run()
    return list(results.values())
