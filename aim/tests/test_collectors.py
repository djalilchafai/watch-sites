"""Mastodon and GitHub collection, and the status rules added to every daily prompt."""
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from test_twitter import aim


def page(payload, link=''):
    response = io.BytesIO(aim.dumps(payload).encode())
    response.headers = {'Link': link}
    return response


class MastodonTests(unittest.TestCase):
    now = datetime(2026, 12, 26, 8, tzinfo=aim.PARIS)

    def test_legacy_handle_and_profile_url_are_detected(self):
        sources = ["Terence Tao — blog https://terrytao.wordpress.com/ ; Mathstodon @tao@mathstodon.xyz",
                   {'id': 'src-000000000001', 'name': 'Example', 'kind': 'mastodon',
                    'url': 'https://mathstodon.xyz/@Tao', 'notes': '', 'enabled': True},
                   "Kevin Buzzard — Bluesky @xenaproject.bsky.social"]
        with patch.object(aim, 'read_sources', return_value=sources):
            self.assertEqual(aim.mastodon_accounts(Path('/unused')), [('tao', 'mathstodon.xyz')])

    def test_profile_addresses_but_not_post_addresses(self):
        sources = ["Terence Tao — Mastodon https://mathstodon.xyz/@tao",
                   "Lean — Mastodon https://functional.cafe/@leanprover/ ; official",
                   "Medium — https://medium.com/@someone/a-post"]
        with patch.object(aim, 'read_sources', return_value=sources):
            self.assertEqual(aim.mastodon_accounts(Path('/unused')),
                             [('tao', 'mathstodon.xyz'), ('leanprover', 'functional.cafe')])

    def test_posts_in_window_with_links_and_stop_past_window(self):
        recent = {'id': '20', 'created_at': '2026-12-26T06:00:00.000Z',
                  'url': 'https://mathstodon.xyz/@tao/20',
                  'content': '<p>New paper &amp; code: <a href="https://arxiv.org/abs/2612.00001">arXiv</a> '
                             '<a href="https://mathstodon.xyz/tags/lean" class="hashtag">#lean</a></p>'}
        old = dict(recent, id='10', created_at='2026-12-20T06:00:00.000Z', url='https://mathstodon.xyz/@tao/10')
        with patch.object(aim, 'read_sources', return_value=['Tao — @tao@mathstodon.xyz']), \
             patch.object(aim, 'urlopen', side_effect=[page({'id': '42'}), page([recent, old])]) as fetch:
            [result] = aim.collect_mastodon(Path('/unused'), self.now - timedelta(days=1), self.now)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['network'], 'mastodon')
        [post] = result['posts']
        self.assertEqual(post['text'], 'New paper & code: arXiv #lean')
        self.assertEqual(post['linked_sources'], ['https://arxiv.org/abs/2612.00001'])
        self.assertIn('/api/v1/accounts/42/statuses?', fetch.call_args_list[1].args[0].full_url)

    def test_failure_becomes_a_limitation(self):
        with patch.object(aim, 'read_sources', return_value=['Tao — @tao@mathstodon.xyz']), \
             patch.object(aim, 'urlopen', side_effect=OSError):
            [result] = aim.collect_mastodon(Path('/unused'), self.now - timedelta(days=1), self.now)
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('Collection failed (OSError)', result['limitations'])


class BlueskyTests(unittest.TestCase):
    now = datetime(2026, 12, 26, 8, tzinfo=aim.PARIS)

    def test_stop_after_a_page_older_than_the_window(self):
        def post(rkey, day):
            return {'post': {'uri': 'at://did:plc:abc/app.bsky.feed.post/' + rkey,
                             'record': {'createdAt': '2026-12-%02dT06:00:00Z' % day, 'text': 'Post ' + rkey}}}
        pages = [page({'feed': [post('a', 26), post('b', 24)], 'cursor': 'c1'}),
                 page({'feed': [post('c', 20)], 'cursor': 'c2'})]
        with patch.object(aim, 'read_sources', return_value=['Epoch AI — Bluesky @epochai.bsky.social']), \
             patch.object(aim, 'urlopen', side_effect=pages) as fetch:
            [result] = aim.collect_bluesky(Path('/unused'), self.now - timedelta(days=1), self.now)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual([p['text'] for p in result['posts']], ['Post a'])


class GithubTests(unittest.TestCase):
    now = datetime(2026, 12, 26, 8, tzinfo=aim.PARIS)

    def test_lab_organizations_and_disabled_source(self):
        disabled = {'id': 'src-000000000002', 'name': 'Qwen', 'kind': 'github',
                    'url': 'https://github.com/QwenLM', 'notes': '', 'enabled': False}
        added = {'id': 'src-000000000003', 'name': 'Lean', 'kind': 'github',
                 'url': 'https://github.com/leanprover', 'notes': '', 'enabled': True}
        with patch.object(aim, 'read_sources', return_value=[disabled, added]):
            orgs = aim.github_orgs(Path('/unused'))
        self.assertIn('bytedance-seed', orgs)
        self.assertNotIn('qwenlm', orgs)
        self.assertEqual(orgs[-1], 'leanprover')

    def test_events_are_paginated_within_the_window(self):
        busy = [{'created_at': '2026-12-26T05:00:00Z', 'type': 'PushEvent'}] * 100
        older = [{'created_at': '2026-12-20T05:00:00Z', 'type': 'PushEvent'}]
        labs = {'OpenAI': ('https://openai.com/research/', 'openai', 'openai')}
        with patch.object(aim, 'read_sources', return_value=[]), \
             patch.dict(aim.PRIORITY_RESEARCH_CHANNELS, labs, clear=True), \
             patch.object(aim, 'urlopen', side_effect=[page(busy, 'rel="next"'), page(older)]) as fetch:
            leads, gaps, _ = aim.collect_github(Path('/unused'), self.now - timedelta(days=2), self.now)
        self.assertEqual((leads, gaps), ([], []))
        self.assertEqual(fetch.call_count, 2)
        self.assertIn('/orgs/openai/events?per_page=100&page=2', fetch.call_args_list[1].args[0].full_url)

    def test_new_repositories_and_releases_come_from_the_events(self):
        events = [
            {'created_at': '2026-12-26T05:00:00Z', 'type': 'CreateEvent', 'repo': {'name': 'openai/prover'},
             'payload': {'ref_type': 'repository', 'description': 'A prover'}},
            {'created_at': '2026-12-26T06:00:00Z', 'type': 'CreateEvent', 'repo': {'name': 'openai/prover'},
             'payload': {'ref_type': 'branch'}},
            {'created_at': '2026-12-26T07:00:00Z', 'type': 'ReleaseEvent', 'repo': {'name': 'openai/math'},
             'payload': {'action': 'published', 'release': {
                 'html_url': 'https://github.com/openai/math/releases/tag/v1', 'name': 'v1', 'tag_name': 'v1'}}},
        ]
        labs = {'OpenAI': ('https://openai.com/research/', 'openai', 'openai')}
        with patch.object(aim, 'read_sources', return_value=[]), \
             patch.dict(aim.PRIORITY_RESEARCH_CHANNELS, labs, clear=True), \
             patch.object(aim, 'urlopen', side_effect=[page(events)]):
            leads, gaps, _ = aim.collect_github(Path('/unused'), self.now - timedelta(days=2), self.now)
        self.assertEqual(gaps, [])
        self.assertEqual(len(leads), 2)
        text = json.dumps(leads)
        self.assertIn('https://github.com/openai/prover', text)
        self.assertIn('https://github.com/openai/math/releases/tag/v1', text)

    def test_rate_limit_stops_collection(self):
        labs = {'A': ('https://a.example/', None, 'a'), 'B': ('https://b.example/', None, 'b')}
        limit = HTTPError('https://api.github.com/', 403, 'rate limit', {}, None)
        with patch.object(aim, 'read_sources', return_value=[]), \
             patch.dict(aim.PRIORITY_RESEARCH_CHANNELS, labs, clear=True), \
             patch.object(aim, 'urlopen', side_effect=limit) as fetch:
            leads, gaps, _ = aim.collect_github(Path('/unused'), self.now - timedelta(days=2), self.now)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(gaps, ['GitHub API rate limit reached; 2 of 2 organizations not checked: a, b.'])


class CollectionCountTests(unittest.TestCase):
    def test_github_counts_checked_organizations(self):
        labs = {'A': ('https://a.example/', None, 'a'), 'B': ('https://b.example/', None, 'b')}
        limit = HTTPError('https://api.github.com/', 403, 'rate limit', {}, None)
        with patch.object(aim, 'read_sources', return_value=[]), \
             patch.dict(aim.PRIORITY_RESEARCH_CHANNELS, labs, clear=True), \
             patch.object(aim, 'urlopen', side_effect=[page([]), limit]):
            _, _, checked = aim.collect_github(Path('/unused'), datetime(2026, 12, 25, tzinfo=timezone.utc),
                                               datetime(2026, 12, 27, tzinfo=timezone.utc))
        self.assertEqual(checked, (2, ['b']))

    def test_counts_by_channel(self):
        social = [{'network': 'bluesky', 'actor': 'a', 'status': 'ok'},
                  {'network': 'bluesky', 'actor': 'b', 'status': 'unavailable'},
                  {'network': 'mastodon', 'actor': 'c', 'status': 'partial'}]
        x = [{'actor': 'd', 'status': 'unavailable'}]
        with patch.dict(aim.TWITTER_OPTIONS, credentials=None):
            self.assertEqual(aim.collection_counts((18, ['p', 'q', 'r']), social, x),
                             [['GitHub', 15, 18, ['p', 'q', 'r']], ['Bluesky', 1, 2, ['b']],
                              ['Mastodon', 1, 1, []]])
        with patch.dict(aim.TWITTER_OPTIONS, credentials='/x.json'):
            self.assertIn(['X', 0, 1, ['d']], aim.collection_counts((0, []), social, x))

    def test_page_shows_counts_instead_of_partial(self):
        digest = aim.demo_digest()
        digest['status'] = 'partial'
        now = datetime(2026, 12, 18, 8, tzinfo=aim.PARIS)
        name = '20261218T070000Z-0123abcd.html'
        text = aim.page(digest, now, now, [name], current_archive=name,
                        collection=[['GitHub', 15, 18, ['p', 'q', 'r']], ['X', 19, 19, []]])
        self.assertNotIn('Partial coverage', text)
        self.assertNotIn('News found', text)
        self.assertIn('channel-github channel-short" title="GitHub: 15 of 18 organizations read. Click for details.">GH 15/18</summary>', text)
        self.assertIn('Not read: p, q, r.', text)
        self.assertIn('title="X: 19 of 19 accounts read">X 19/19', text)
        self.assertIn('>Limited</a>', text)
        self.assertIn('Partial coverage', aim.page(digest, now, now, [name], current_archive=name))
        record = {'generated_at': now.isoformat(), 'window_start': now.isoformat(), 'archive': name,
                  'digest': dict(digest, status='ok'), 'collection': [['GitHub', 19, 18, []]]}
        with self.assertRaises(ValueError):
            aim.validate_record(record)


class WebsiteCheckTests(unittest.TestCase):
    def test_sites_without_readable_text_are_named(self):
        sources = ["Blog — https://blog.example/ ; notes",
                   "Tao — Mastodon https://mathstodon.xyz/@tao",
                   {'id': 'src-0123456789ab', 'name': 'Site', 'kind': 'website',
                    'url': 'https://site.example/', 'notes': '', 'enabled': True}]
        labs = {'Lab': ('https://lab.example/', None, None)}
        pages = {'https://blog.example/': '<p>' + 'word ' * 60 + '</p>',
                 'https://site.example/': '<script>' + 'word ' * 500 + '</script><div id=app></div>'}

        def fetch(request, timeout):
            if request.full_url not in pages:
                raise OSError('refused')
            response = io.BytesIO(pages[request.full_url].encode())
            response.__enter__ = lambda: response
            return response
        with patch.object(aim, 'read_sources', return_value=sources), \
             patch.dict(aim.PRIORITY_RESEARCH_CHANNELS, labs, clear=True), \
             patch.object(aim, 'urlopen', side_effect=lambda r, timeout: Page(pages, r)):
            self.assertEqual(aim.check_websites(Path('/unused')), (3, ['Site', 'Lab']))


class Page(io.BytesIO):
    def __init__(self, pages, request):
        if request.full_url not in pages:
            raise OSError('refused')
        super().__init__(pages[request.full_url].encode())


class StatusRuleTests(unittest.TestCase):
    def test_standing_limitations_do_not_make_partial(self):
        self.assertIn('need JavaScript', aim.STATUS_INSTRUCTIONS)
        self.assertIn('status\nrules below', aim.PROMPT)


if __name__ == '__main__':
    unittest.main()
