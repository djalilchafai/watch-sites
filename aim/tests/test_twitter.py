"""Offline checks: no real tokens, API calls or paid reads."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

spec = importlib.util.spec_from_file_location('aim', Path(__file__).resolve().parents[1] / 'aim.py')
aim = importlib.util.module_from_spec(spec)
spec.loader.exec_module(aim)
# The modules of AIM, found once aim.py is loaded.
import private_files
import watch_twitter


class Response:
    def __init__(self, payload):
        self.body = json.dumps(payload).encode()
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, limit):
        return self.body[:limit]


class TwitterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'private').mkdir()
        (self.root / 'sources.json').write_text(json.dumps(['Alice — X : @alice']))
        self.credentials = self.root / 'twitter.json'
        self.credentials.write_text('{"bearer_token":"FAKE_SECRET"}')
        self.credentials.chmod(0o600)
        self.options = patch.dict(private_files.TWITTER_OPTIONS, credentials=self.credentials,
                                  budget_cents=500, max_posts=30)
        self.options.start()
        self.addCleanup(self.options.stop)
        self.end = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(seconds=1)
        self.start = self.end - timedelta(days=1)
        self.calls = []

    def fetch(self, payloads):
        def open_request(req, timeout):
            self.calls.append(req)
            self.assertLessEqual(timeout, 10)
            self.assertEqual(req.get_header('Authorization'), 'Bearer FAKE_SECRET')
            value = next(payloads)
            if isinstance(value, Exception):
                raise value
            return Response(value)
        with patch.object(watch_twitter, 'build_opener') as build:
            build.return_value.open.side_effect = open_request
            return watch_twitter.collect_twitter(self.root, self.start, self.end)

    def user(self):
        return {'data': {'id': '123', 'username': 'alice'}}

    def post(self, pid='456'):
        return {'id': pid, 'created_at': (self.start + timedelta(hours=1)).isoformat(),
                'text': 'short', 'note_post': {'text': 'Full mathematical announcement'},
                'entities': {'urls': [{'expanded_url': 'https://example.org/paper'}]}}

    def state(self):
        return private_files.load(self.root / 'private/twitter-state.json')

    def test_dated_posts_and_cache_avoid_overlapping_paid_reads(self):
        result = self.fetch(iter([self.user(), {'data': [self.post()], 'meta': {}}]))
        self.assertEqual(result[0]['status'], 'ok')
        self.assertEqual(result[0]['posts'][0]['text'], 'Full mathematical announcement')
        self.assertEqual(self.state()['reserved_milliusd'], 15)
        params = parse_qs(urlsplit(self.calls[-1].full_url).query)
        self.assertEqual(params['exclude'], ['replies,retweets'])
        self.assertEqual(params['max_results'], ['5'])
        self.assertEqual(params['post.fields'], ['created_at,text,entities,note_post'])
        result = self.fetch(iter([]))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(len(result[0]['posts']), 1)
        self.assertEqual(result[0]['status'], 'ok')
        self.assertNotIn('FAKE_SECRET', json.dumps(result) + json.dumps(self.state()))

    def test_fractional_window_uses_valid_api_dates_and_exact_cache_range(self):
        self.start = self.start.replace(microsecond=240844)
        self.end = self.end.replace(microsecond=640084)
        before = self.post('455')
        before['created_at'] = self.start.replace(microsecond=0).isoformat()
        after = self.post('457')
        after['created_at'] = (self.end + timedelta(microseconds=1)).isoformat()
        result = self.fetch(iter([self.user(), {'data': [before, self.post(), after], 'meta': {}}]))
        params = parse_qs(urlsplit(self.calls[-1].full_url).query)
        self.assertEqual(params['start_time'], [self.start.replace(microsecond=0).isoformat().replace('+00:00', 'Z')])
        self.assertEqual(params['end_time'], [(self.end.replace(microsecond=0) + timedelta(seconds=1)).isoformat().replace('+00:00', 'Z')])
        self.assertEqual([p['url'].rsplit('/', 1)[-1] for p in result[0]['posts']], ['456'])
        self.assertEqual(self.state()['accounts']['alice']['ranges'], [[self.start.isoformat(), self.end.isoformat()]])
        self.assertEqual(self.fetch(iter([]))[0]['status'], 'ok')

    def test_budget_reserves_before_request_and_refuses_overrun(self):
        private_files.TWITTER_OPTIONS['budget_cents'] = 3  # Cannot fund lookup + minimum page.
        result = self.fetch(iter([]))
        self.assertEqual(self.calls, [])
        self.assertIn('monthly budget', result[0]['limitations'])
        private_files.TWITTER_OPTIONS['budget_cents'] = 4
        result = self.fetch(iter([self.user(), TimeoutError('FAKE_SECRET')]))
        self.assertEqual(self.state()['reserved_milliusd'], 35)
        self.assertNotIn('FAKE_SECRET', json.dumps(result))
        self.fetch(iter([]))
        self.assertEqual(len(self.calls), 2)

    def test_pagination_partial_and_rotation(self):
        (self.root / 'sources.json').write_text(json.dumps(['Alice — X : @alice', 'Bob — X : @bob']))
        private_files.TWITTER_OPTIONS['max_posts'] = 5
        result = self.fetch(iter([self.user(), {'data': [self.post(str(i)) for i in range(5)],
                                                  'meta': {'next_token': 'next'}}]))
        self.assertEqual(result[0]['status'], 'partial')
        self.assertEqual(result[1]['status'], 'unavailable')
        self.assertEqual(self.state()['rotation'], 1)
        self.assertEqual(self.state()['accounts']['alice']['ranges'], [])
        self.fetch(iter([{'data': {'id': '124', 'username': 'bob'}},
                         {'data': [self.post(str(i + 10)) for i in range(5)], 'meta': {}}]))
        self.assertIn('/username/bob', self.calls[2].full_url)

    def test_first_page_of_every_account_before_later_pages(self):
        (self.root / 'sources.json').write_text(json.dumps(['Alice — X : @alice', 'Bob — X : @bob']))
        private_files.TWITTER_OPTIONS['max_posts'] = 15
        result = self.fetch(iter([
            self.user(), {'data': [self.post(str(i)) for i in range(5)], 'meta': {'next_token': 'a2'}},
            {'data': {'id': '124', 'username': 'bob'}}, {'data': [self.post('20')], 'meta': {}},
            {'data': [self.post(str(i + 5)) for i in range(5)], 'meta': {'next_token': 'a3'}}]))
        urls = [call.full_url for call in self.calls]
        self.assertIn('/username/bob', urls[2])
        self.assertIn('pagination_token=a2', urls[4])
        self.assertEqual(len(urls), 5)  # 11 posts read: too few left for a third page.
        self.assertEqual(result[1]['status'], 'ok')
        self.assertEqual(result[0]['status'], 'partial')
        self.assertEqual(len(result[0]['posts']), 10)
        self.assertIn('Pagination or post cap reached', result[0]['limitations'])

    def test_rate_limit_on_a_later_page_keeps_first_pages(self):
        (self.root / 'sources.json').write_text(json.dumps(['Alice — X : @alice', 'Bob — X : @bob']))
        result = self.fetch(iter([
            self.user(), {'data': [self.post(str(i)) for i in range(5)], 'meta': {'next_token': 'a2'}},
            {'data': {'id': '124', 'username': 'bob'}},
            {'data': [self.post(str(i + 10)) for i in range(5)], 'meta': {'next_token': 'b2'}},
            HTTPError('https://api.x.com', 429, 'FAKE_SECRET', {}, None)]))
        self.assertEqual(len(self.calls), 5)
        self.assertEqual([r['status'] for r in result], ['partial', 'partial'])
        self.assertIn('Collection stopped (HTTP 429)', result[0]['limitations'])
        self.assertIn('Collection stopped after HTTP 429; timeline incomplete', result[1]['limitations'])
        self.assertEqual(len(result[1]['posts']), 5)

    def test_auth_failure_stops_all_accounts_without_exposing_response(self):
        (self.root / 'sources.json').write_text(json.dumps(['Alice — X : @alice', 'Bob — X : @bob']))
        result = self.fetch(iter([HTTPError('https://api.x.com', 401, 'FAKE_SECRET', {}, None)]))
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(all('HTTP 401' in r['limitations'] for r in result))
        self.assertNotIn('FAKE_SECRET', json.dumps(result))

    def test_budget_month_reset_and_id_reuse(self):
        self.fetch(iter([self.user(), {'data': [], 'meta': {}}]))
        state = self.state()
        state.update(month='2000-01', reserved_milliusd=5000)
        state['accounts']['alice']['ranges'] = []
        private_files.atomic_write(self.root / 'private/twitter-state.json', private_files.dumps(state))
        self.fetch(iter([{'data': [], 'meta': {}}]))
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.state()['reserved_milliusd'], 0)

    def test_private_credentials_and_disabled_collection(self):
        self.credentials.chmod(0o644)
        with self.assertRaisesRegex(ValueError, '0600'):
            watch_twitter.twitter_credentials(self.credentials)
        self.credentials.chmod(0o600)
        symlink = self.root / 'link.json'
        symlink.symlink_to(self.credentials)
        with self.assertRaises(ValueError):
            watch_twitter.twitter_credentials(symlink)
        private_files.TWITTER_OPTIONS['credentials'] = None
        result = self.fetch(iter([]))
        self.assertEqual(result[0]['status'], 'unavailable')
        self.assertFalse((self.root / 'private/twitter-state.json').exists())

    def test_historical_window_does_not_reuse_newer_coverage(self):
        self.fetch(iter([self.user(), {'data': [self.post()], 'meta': {}}]))
        self.start -= timedelta(days=10)
        self.end -= timedelta(days=10)
        result = self.fetch(iter([{'data': [], 'meta': {}}]))
        self.assertEqual(result[0]['posts'], [])
        self.assertEqual(len(self.calls), 3)

    def test_corrupt_state_skips_x_without_request_and_logs_an_error(self):
        state = self.root / 'private/twitter-state.json'
        for content in ('{"month": ', '{"month": "2026-12", "reserved_milliusd": "many"}'):
            state.write_text(content)
            with self.assertLogs(level='ERROR') as logs:
                result = self.fetch(iter([]))
            self.assertEqual(self.calls, [])
            self.assertEqual(result[0]['status'], 'unavailable')
            self.assertIn('budget state is unreadable', result[0]['limitations'])
            self.assertIn('X collection skipped', logs.output[0])
            self.assertEqual(state.read_text(), content)

    def test_redirects_never_forward_token(self):
        self.assertIsNone(watch_twitter.NoTwitterRedirect().redirect_request(
            None, None, 302, '', {}, 'https://example.org'))


if __name__ == '__main__':
    unittest.main()
