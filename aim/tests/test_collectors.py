"""Mastodon and GitHub collection, and the status rules added to every daily prompt."""
import gzip
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import test_twitter  # noqa: F401  (loads aim.py, which finds the modules)
import digests
import edition_files
import html_pages
import private_files
import prompts
import research_leads
import source_list
import watch_bluesky
import watch_github
import watch_mastodon
import watch_websites


def page(payload, link=''):
    response = io.BytesIO(private_files.dumps(payload).encode())
    response.headers = {'Link': link}
    return response


class MastodonTests(unittest.TestCase):
    now = datetime(2026, 12, 26, 8, tzinfo=private_files.PARIS)

    def test_legacy_handle_and_profile_url_are_detected(self):
        sources = ["Terence Tao — blog https://terrytao.wordpress.com/ ; Mathstodon @tao@mathstodon.xyz",
                   {'id': 'src-000000000001', 'name': 'Example', 'kind': 'mastodon',
                    'url': 'https://mathstodon.xyz/@Tao', 'notes': '', 'enabled': True},
                   "Kevin Buzzard — Bluesky @xenaproject.bsky.social"]
        with patch.object(source_list, 'read_sources', return_value=sources):
            self.assertEqual(watch_mastodon.mastodon_accounts(Path('/unused')), [('tao', 'mathstodon.xyz')])

    def test_profile_addresses_but_not_post_addresses(self):
        sources = ["Terence Tao — Mastodon https://mathstodon.xyz/@tao",
                   "Lean — Mastodon https://functional.cafe/@leanprover/ ; official",
                   "Medium — https://medium.com/@someone/a-post"]
        with patch.object(source_list, 'read_sources', return_value=sources):
            self.assertEqual(watch_mastodon.mastodon_accounts(Path('/unused')),
                             [('tao', 'mathstodon.xyz'), ('leanprover', 'functional.cafe')])

    def test_posts_in_window_with_links_and_stop_past_window(self):
        recent = {'id': '20', 'created_at': '2026-12-26T06:00:00.000Z',
                  'url': 'https://mathstodon.xyz/@tao/20',
                  'content': '<p>New paper &amp; code: <a href="https://arxiv.org/abs/2612.00001">arXiv</a> '
                             '<a href="https://mathstodon.xyz/tags/lean" class="hashtag">#lean</a></p>'}
        old = dict(recent, id='10', created_at='2026-12-20T06:00:00.000Z', url='https://mathstodon.xyz/@tao/10')
        with patch.object(source_list, 'read_sources', return_value=['Tao — @tao@mathstodon.xyz']), \
             patch.object(watch_mastodon, 'urlopen', side_effect=[page({'id': '42'}), page([recent, old])]) as fetch:
            [result] = watch_mastodon.collect_mastodon(Path('/unused'), self.now - timedelta(days=1), self.now)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['network'], 'mastodon')
        [post] = result['posts']
        self.assertEqual(post['text'], 'New paper & code: arXiv #lean')
        self.assertEqual(post['linked_sources'], ['https://arxiv.org/abs/2612.00001'])
        self.assertIn('/api/v1/accounts/42/statuses?', fetch.call_args_list[1].args[0].full_url)

    def test_failure_becomes_a_limitation(self):
        with patch.object(source_list, 'read_sources', return_value=['Tao — @tao@mathstodon.xyz']), \
             patch.object(watch_mastodon, 'urlopen', side_effect=OSError):
            [result] = watch_mastodon.collect_mastodon(Path('/unused'), self.now - timedelta(days=1), self.now)
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('Collection failed (OSError)', result['limitations'])


class BlueskyTests(unittest.TestCase):
    now = datetime(2026, 12, 26, 8, tzinfo=private_files.PARIS)

    def test_stop_after_a_page_older_than_the_window(self):
        def post(rkey, day):
            return {'post': {'uri': 'at://did:plc:abc/app.bsky.feed.post/' + rkey,
                             'record': {'createdAt': '2026-12-%02dT06:00:00Z' % day, 'text': 'Post ' + rkey}}}
        pages = [page({'feed': [post('a', 26), post('b', 24)], 'cursor': 'c1'}),
                 page({'feed': [post('c', 20)], 'cursor': 'c2'})]
        with patch.object(source_list, 'read_sources', return_value=['Epoch AI — Bluesky @epochai.bsky.social']), \
             patch.object(watch_bluesky, 'urlopen', side_effect=pages) as fetch:
            [result] = watch_bluesky.collect_bluesky(Path('/unused'), self.now - timedelta(days=1), self.now)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual([p['text'] for p in result['posts']], ['Post a'])


class GithubTests(unittest.TestCase):
    now = datetime(2026, 12, 26, 8, tzinfo=private_files.PARIS)

    def test_lab_organizations_and_disabled_source(self):
        disabled = {'id': 'src-000000000002', 'name': 'Qwen', 'kind': 'github',
                    'url': 'https://github.com/QwenLM', 'notes': '', 'enabled': False}
        added = {'id': 'src-000000000003', 'name': 'Lean', 'kind': 'github',
                 'url': 'https://github.com/leanprover', 'notes': '', 'enabled': True}
        with patch.object(source_list, 'read_sources', return_value=[disabled, added]):
            orgs = watch_github.github_orgs(Path('/unused'))
        self.assertIn('bytedance-seed', orgs)
        self.assertNotIn('qwenlm', orgs)
        self.assertEqual(orgs[-1], 'leanprover')

    def test_events_are_paginated_within_the_window(self):
        busy = [{'created_at': '2026-12-26T05:00:00Z', 'type': 'PushEvent'}] * 100
        older = [{'created_at': '2026-12-20T05:00:00Z', 'type': 'PushEvent'}]
        labs = {'OpenAI': ('https://openai.com/research/', 'openai', 'openai')}
        with patch.object(source_list, 'read_sources', return_value=[]), \
             patch.dict(source_list.PRIORITY_RESEARCH_CHANNELS, labs, clear=True), \
             patch.object(watch_github, 'urlopen', side_effect=[page(busy, 'rel="next"'), page(older)]) as fetch:
            leads, gaps, _ = watch_github.collect_github(Path('/unused'), self.now - timedelta(days=2), self.now)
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
        with patch.object(source_list, 'read_sources', return_value=[]), \
             patch.dict(source_list.PRIORITY_RESEARCH_CHANNELS, labs, clear=True), \
             patch.object(watch_github, 'urlopen', side_effect=[page(events)]):
            leads, gaps, _ = watch_github.collect_github(Path('/unused'), self.now - timedelta(days=2), self.now)
        self.assertEqual(gaps, [])
        self.assertEqual(len(leads), 2)
        text = json.dumps(leads)
        self.assertIn('https://github.com/openai/prover', text)
        self.assertIn('https://github.com/openai/math/releases/tag/v1', text)

    def test_rate_limit_stops_collection(self):
        labs = {'A': ('https://a.example/', None, 'a'), 'B': ('https://b.example/', None, 'b')}
        limit = HTTPError('https://api.github.com/', 403, 'rate limit', {}, None)
        with patch.object(source_list, 'read_sources', return_value=[]), \
             patch.dict(source_list.PRIORITY_RESEARCH_CHANNELS, labs, clear=True), \
             patch.object(watch_github, 'urlopen', side_effect=limit) as fetch:
            leads, gaps, _ = watch_github.collect_github(Path('/unused'), self.now - timedelta(days=2), self.now)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(gaps, ['GitHub API rate limit reached; 2 of 2 organizations not checked: a, b.'])


class CollectionCountTests(unittest.TestCase):
    def test_github_counts_checked_organizations(self):
        labs = {'A': ('https://a.example/', None, 'a'), 'B': ('https://b.example/', None, 'b')}
        limit = HTTPError('https://api.github.com/', 403, 'rate limit', {}, None)
        with patch.object(source_list, 'read_sources', return_value=[]), \
             patch.dict(source_list.PRIORITY_RESEARCH_CHANNELS, labs, clear=True), \
             patch.object(watch_github, 'urlopen', side_effect=[page([]), limit]):
            _, _, checked = watch_github.collect_github(Path('/unused'), datetime(2026, 12, 25, tzinfo=timezone.utc),
                                               datetime(2026, 12, 27, tzinfo=timezone.utc))
        self.assertEqual(checked, (2, ['b']))

    def test_counts_by_channel(self):
        social = [{'network': 'bluesky', 'actor': 'a', 'status': 'ok'},
                  {'network': 'bluesky', 'actor': 'b', 'status': 'unavailable'},
                  {'network': 'mastodon', 'actor': 'c', 'status': 'partial'}]
        x = [{'actor': 'd', 'status': 'unavailable'}]
        with patch.dict(private_files.TWITTER_OPTIONS, credentials=None):
            self.assertEqual(html_pages.collection_counts((18, ['p', 'q', 'r']), social, x),
                             [['GitHub', 15, 18, ['p', 'q', 'r']], ['Bluesky', 1, 2, ['b']],
                              ['Mastodon', 1, 1, []]])
        with patch.dict(private_files.TWITTER_OPTIONS, credentials='/x.json'):
            self.assertIn(['X', 0, 1, ['d']], html_pages.collection_counts((0, []), social, x))

    def test_page_shows_counts_instead_of_partial(self):
        digest = digests.demo_digest()
        digest['status'] = 'partial'
        now = datetime(2026, 12, 18, 8, tzinfo=private_files.PARIS)
        name = '20261218T070000Z-0123abcd.html'
        text = html_pages.page(digest, now, now, [name], current_archive=name,
                        collection=[['GitHub', 15, 18, ['p', 'q', 'r']], ['X', 19, 19, []]])
        self.assertNotIn('Partial coverage', text)
        self.assertNotIn('News found', text)
        self.assertIn('channel-github channel-short" title="GitHub: 15 of 18 organizations read. Click for details.">GH 15/18</summary>', text)
        self.assertIn('Not read: p, q, r.', text)
        self.assertIn('title="X: 19 of 19 accounts read">X 19/19', text)
        self.assertIn('>Limited</a>', text)
        self.assertIn('Partial coverage', html_pages.page(digest, now, now, [name], current_archive=name))
        record = {'generated_at': now.isoformat(), 'window_start': now.isoformat(), 'archive': name,
                  'digest': dict(digest, status='ok'), 'collection': [['GitHub', 19, 18, []]]}
        with self.assertRaises(ValueError):
            edition_files.validate_record(record)


class WebsiteCheckTests(unittest.TestCase):
    WORDS = '<p>' + 'word ' * 60 + '</p>'
    EMPTY = '<script>' + 'word ' * 500 + '</script><div id=app></div>'

    def check(self, pages, rendered, browser='/usr/bin/chromium'):
        """pages: URL -> HTML, bytes (sent as gzip) or an exception; rendered: the same after JavaScript."""
        sources = [{'id': 'src-0123456789ab', 'name': url.split('/')[2].split('.')[0], 'kind': 'website',
                    'url': url, 'notes': '', 'enabled': True} for url in pages]

        def render(_, url):
            result = rendered[url]
            if isinstance(result, list):  # One result per try.
                result = result.pop(0)
            if isinstance(result, Exception):
                raise result
            return result
        with patch.object(source_list, 'read_sources', return_value=sources), \
             patch.dict(source_list.PRIORITY_RESEARCH_CHANNELS, {}, clear=True), \
             patch.object(watch_websites, 'browser_path', return_value=browser), \
             patch.object(watch_websites, 'render_html', side_effect=render), \
             patch.object(watch_websites, 'urlopen', side_effect=lambda r, timeout: Page(pages[r.full_url])):
            return watch_websites.check_websites(Path('/unused'))

    def test_list_of_websites(self):
        sources = ["Blog — https://blog.example/ ; notes",
                   "Tao — Mastodon https://mathstodon.xyz/@tao"]
        with patch.object(source_list, 'read_sources', return_value=sources), \
             patch.dict(source_list.PRIORITY_RESEARCH_CHANNELS, {
                 'Lab': ('https://lab.example/', None, None), 'No page': (None, None, 'no-page')}, clear=True):
            self.assertEqual([url for _, url in watch_websites.website_list(Path('/unused'))],
                             ['https://blog.example/', 'https://lab.example/'])

    def test_labs_without_a_page_of_news(self):
        for lab, (website, _, org) in source_list.PRIORITY_RESEARCH_CHANNELS.items():
            self.assertTrue(website or org, lab)
        self.assertTrue(research_leads.official_research_channel('https://www.stepfun.com/article'))
        self.assertTrue(research_leads.official_research_channel('https://github.com/stepfun-ai/model'))
        self.assertFalse(research_leads.official_research_channel('https://unknown.example/article'))

    def test_browser_reads_only_the_empty_pages(self):
        total, missing, pages = self.check(
            {'https://blog.example/': self.WORDS, 'https://app.example/': self.EMPTY,
             'https://void.example/': self.EMPTY, 'https://slow.example/': self.EMPTY},
            {'https://app.example/': self.WORDS, 'https://void.example/': self.EMPTY,
             'https://slow.example/': subprocess.TimeoutExpired('chromium', 30)})
        self.assertEqual(total, 4)
        self.assertEqual(missing, ['void (little text, even with a browser)', 'slow (browser timeout)'])
        self.assertEqual([(p['name'], p['url']) for p in pages], [('app', 'https://app.example/')])
        self.assertTrue(pages[0]['text'].startswith('word word'))

    def test_a_stalled_browser_is_tried_once_more(self):
        stall = subprocess.TimeoutExpired('chromium', 25)
        url = 'https://app.example/'
        self.assertEqual(self.check({url: self.EMPTY}, {url: [stall, self.WORDS]})[1], [])
        self.assertEqual(self.check({url: self.EMPTY}, {url: [stall, stall, self.WORDS]})[1],
                         ['app (browser timeout)'])

    def test_causes_are_named(self):
        _, missing, _ = self.check(
            {'https://gone.example/': HTTPError('https://gone.example/', 404, 'Not Found', {}, None),
             'https://late.example/': URLError(TimeoutError('timed out')),
             'https://down.example/': OSError('refused')}, {})
        self.assertEqual(missing, ['gone (HTTP 404)', 'late (timeout)', 'down (connection failed)'])

    def test_no_browser(self):
        self.assertEqual(self.check({'https://app.example/': self.EMPTY}, {}, browser=None),
                         (1, ['app (needs JavaScript, no browser installed)'], []))

    def test_long_name_keeps_its_cause_within_the_record_limit(self):
        name = self.check({'https://' + 'x' * 120 + '.example/': self.EMPTY}, {}, browser=None)[1][0]
        self.assertEqual(len(name), 100)
        self.assertTrue(name.endswith('x (needs JavaScript, no browser installed)'))

    def test_gzip_is_decompressed(self):
        packed = gzip.compress(self.EMPTY.encode())
        self.assertEqual(self.check({'https://zip.example/': gzip.compress(self.WORDS.encode())}, {}), (1, [], []))
        self.assertEqual(self.check({'https://zip.example/': packed}, {'https://zip.example/': self.EMPTY})[1],
                         ['zip (little text, even with a browser)'])


class Page(io.BytesIO):
    def __init__(self, content):
        if isinstance(content, Exception):
            raise content
        packed = isinstance(content, bytes)
        super().__init__(content if packed else content.encode())
        self.headers = {'Content-Encoding': 'gzip'} if packed else {}


class StatusRuleTests(unittest.TestCase):
    def test_standing_limitations_do_not_make_partial(self):
        self.assertIn('need JavaScript', prompts.STATUS_INSTRUCTIONS)
        self.assertIn('status\nrules below', prompts.PROMPT)


if __name__ == '__main__':
    unittest.main()
