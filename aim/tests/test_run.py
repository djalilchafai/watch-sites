"""Whole runs with stubs: no Codex, no network, no paid call."""
import copy
import fcntl
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from test_twitter import aim
import digests
import edition_files
import engines
import history
import html_pages
import private_files
import watch_bluesky
import watch_github
import watch_mastodon
import watch_twitter
import watch_websites

SEARCH_EVENT = '{"type": "item.completed", "item": {"type": "web_search", "results": []}}\n'


def digest():
    result = digests.demo_digest()
    for number, item in enumerate(result['items']):
        item['sources'] = [{'label': 'Primary source', 'url': 'https://example.org/' + str(number)}]
    return result


def fake_codex(answer, events=SEARCH_EVENT):
    def run(root, config, prompt, logbase, output_schema=digests.SCHEMA):
        Path(str(logbase) + '.events.jsonl').write_text(events)
        return copy.deepcopy(answer)
    return run


class Installation(unittest.TestCase):
    """A fresh private directory and public directory, initialized without Codex."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for options in (private_files.RUNTIME_OPTIONS, private_files.TWITTER_OPTIONS):
            patcher = patch.dict(options)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.base = Path(self.tmp.name)
        self.root = self.base / 'aim-private'
        self.public = self.base / 'html'
        self.common = ['--private-dir', str(self.root), '--output-dir', str(self.public)]
        self.assertEqual(aim.main(self.common + ['--init']), 0)

    def run_main(self, *options, answer=None, events=SEARCH_EVENT):
        """A research run whose network collectors and Codex are stubs."""
        with patch.object(watch_bluesky, 'collect_bluesky', return_value=[]), \
             patch.object(watch_mastodon, 'collect_mastodon', return_value=[]), \
             patch.object(watch_websites, 'check_websites', return_value=(0, [], [])), \
             patch.object(watch_github, 'collect_github', return_value=([], [], (0, []))), \
             patch.object(engines, 'run_engine', side_effect=fake_codex(answer or digest(), events)) as codex:
            code = aim.main(self.common + list(options))
        return code, codex

    def save_edition(self, stamp, latest=True):
        generated = datetime.strptime(stamp, '%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
        record = {'generated_at': generated.isoformat(),
                  'window_start': (generated - timedelta(days=1)).isoformat(),
                  'archive': stamp + '-0123abcd.html', 'digest': digest()}
        (self.root / 'private' / ('edition-' + stamp + '-0123abcd.json')).write_text(json.dumps(record))
        if latest:
            (self.root / 'private/latest.json').write_text(json.dumps(record))
        return record


class ValidationTests(unittest.TestCase):
    today = date(2026, 12, 18)

    def test_invalid_items_and_sources_are_dropped_and_the_rest_is_kept(self):
        answer = digest()
        answer['items'][0]['author'] = ''
        answer['items'][1]['sources'].append({'label': 'Odd link', 'url': 'http://localhost/x'})
        answer['items'][2]['published_date'] = '2027-01-01'
        answer['coverage'].append('')
        with self.assertLogs(level='WARNING') as logs:
            cleaned = digests.clean_digest(answer, self.today)
        digests.validate_digest(cleaned, self.today)
        self.assertEqual([item['title'] for item in cleaned['items']], [answer['items'][1]['title']])
        self.assertEqual(len(cleaned['items'][0]['sources']), 1)
        self.assertEqual(cleaned['status'], 'ok')
        self.assertIn('omitted from this edition: 2 (invalid', cleaned['coverage'][-1])
        self.assertEqual(len(logs.output), 3)
        with self.assertRaises(ValueError):
            digests.validate_digest(answer, self.today)

    def test_an_edition_left_without_items_is_partial_and_a_valid_answer_is_unchanged(self):
        answer = digest()
        self.assertEqual(digests.clean_digest(answer, self.today), answer)
        for item in answer['items']:
            item['sources'] = []
        with self.assertLogs(level='WARNING'):
            cleaned = digests.clean_digest(answer, self.today)
        digests.validate_digest(cleaned, self.today)
        self.assertEqual((cleaned['status'], cleaned['items']), ('partial', []))

    def test_hostile_text_is_escaped_in_every_page(self):
        hostile = '<script>alert(1)</script><img src=x onerror=alert(2)>"\'&'
        answer = digest()
        for item in answer['items']:
            for key in ('title', 'author', 'summary', 'interest', 'claim_status', 'limits'):
                item[key] = hostile
            item['sources'] = [{'label': hostile, 'url': 'https://example.org/?a=1&b="x"'.replace('"', '%22')}]
        answer['summary'] = hostile
        answer['coverage'] = [hostile]
        digests.validate_digest(answer, self.today)
        now = datetime(2026, 12, 18, 8, tzinfo=private_files.PARIS)
        name = '20261218T070000Z-0123abcd.html'
        record = {'generated_at': now.isoformat(), 'window_start': now.isoformat(),
                  'archive': name, 'digest': answer}
        for text in (html_pages.page(answer, now, now, [name], current_archive=name),
                     html_pages.page(answer, now, now, [name], archive=True, current_archive=name),
                     html_pages.browse_page({name: record}, [name])):
            self.assertNotIn('<script>alert', text)
            self.assertNotIn('<img', text)
            self.assertNotIn('onerror=alert(2)>"', text)
            self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', text)
            self.assertNotIn('http-equiv="refresh"', text)


class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.home = self.base / 'home'
        self.package = self.home / '.local/lib/node_modules/@openai/codex'
        (self.package / 'bin').mkdir(parents=True)
        (self.package / 'package.json').write_text('{}')
        self.script = self.package / 'bin/codex.js'
        self.script.write_text('#!/bin/sh\necho "fake-codex $@"\n')
        self.script.chmod(0o755)
        (self.home / '.local/bin').mkdir()
        (self.home / '.local/bin/codex').symlink_to('../lib/node_modules/@openai/codex/bin/codex.js')
        (self.home / '.codex').mkdir()
        (self.home / 'package.json').write_text('{}')  # Must never make the whole home visible.
        self.secret = self.home / 'aim-private/twitter.json'
        self.secret.parent.mkdir()
        self.secret.write_text('{"bearer_token": "FAKE_SECRET"}')
        self.work = self.base / 'work'
        self.work.mkdir()
        self.config = dict(private_files.RUNTIME_OPTIONS, codex_bin=str(self.home / '.local/bin/codex'), extra_path=[])
        environment = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'HTTPS_PROXY': 'http://proxy.example:3128',
                       'TWITTER_BEARER': 'FAKE_SECRET', 'HOME': str(self.home)}
        for patcher in (patch.dict(os.environ, environment, clear=True),
                        patch.object(Path, 'home', return_value=self.home)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_command_shows_codex_only_its_program_state_and_work_directory(self):
        with patch.object(shutil, 'which', side_effect=lambda name, path=None: (
                '/usr/bin/bwrap' if name == 'bwrap' else name)):
            command, environment = engines.engine_sandbox(self.config, self.work)
        self.assertEqual(command[:4], ['/usr/bin/bwrap', '--unshare-all', '--share-net', '--die-with-parent'])
        self.assertEqual(command[-2:], ['--', str(self.script)])
        binds = [(command[i], command[i + 1]) for i, word in enumerate(command)
                 if word in ('--bind', '--ro-bind', '--ro-bind-try')]
        writable = [source for kind, source in binds if kind == '--bind']
        self.assertEqual(writable, [str(self.home / '.codex'), str(self.work)])
        self.assertIn(('--ro-bind', str(self.package)), binds)
        for kind, source in binds:
            self.assertNotIn(Path(source), (Path('/'), self.home, *self.home.parents, self.secret.parent))
        self.assertEqual(command[command.index('--chdir') + 1], str(self.work))
        self.assertEqual(environment, {'PATH': '/usr/bin:/bin:/usr/local/bin', 'HOME': str(self.home),
                                       'LANG': 'C.UTF-8', 'HTTPS_PROXY': 'http://proxy.example:3128'})

    def test_missing_bwrap_or_codex_is_reported(self):
        with patch.object(shutil, 'which', return_value=None), self.assertRaisesRegex(RuntimeError, 'bwrap'):
            engines.engine_sandbox(self.config, self.work)
        with patch.object(shutil, 'which', side_effect=lambda name, path=None: (
                '/usr/bin/bwrap' if name == 'bwrap' else None)), self.assertRaisesRegex(RuntimeError, 'Codex'):
            engines.engine_sandbox(self.config, self.work)

    @unittest.skipUnless(shutil.which('bwrap'), 'bubblewrap is not installed')
    def test_real_sandbox_hides_the_home_and_private_directories(self):
        command, environment = engines.engine_sandbox(self.config, self.work)
        result = subprocess.run(command + ['--version'], env=environment, capture_output=True, text=True)
        if result.returncode and 'fake-codex' not in result.stdout:
            self.skipTest('bubblewrap cannot create a sandbox here: ' + result.stderr.strip())
        self.assertEqual(result.stdout, 'fake-codex --version\n')
        probe = ('test -r "$1" && echo secret-readable; ls "$HOME"; touch made-here && echo work-writable; '
                 'touch "$HOME/.codex/x" && echo state-writable; touch /usr/x 2>/dev/null || echo system-read-only')
        result = subprocess.run(command[:-1] + ['/bin/sh', '-c', probe, 'sh', str(self.secret)],
                                env=environment, capture_output=True, text=True)
        self.assertEqual(result.stdout.split(), ['work-writable', 'state-writable', 'system-read-only'])
        self.assertTrue((self.work / 'made-here').is_file())


class RunTests(Installation):
    def test_failed_free_check_stops_before_any_paid_call(self):
        with patch.object(shutil, 'which', return_value=None), \
             patch.object(watch_twitter, 'collect_twitter') as twitter:
            code, codex = self.run_main()
        self.assertEqual(code, 1)
        codex.assert_not_called()
        twitter.assert_not_called()
        self.assertFalse((self.public / 'index.html').exists())

    def test_invalid_saved_edition_stops_before_any_paid_call(self):
        record = self.save_edition('20261217T070000Z', latest=False)
        record['digest']['items'][0]['sources'] = []
        (self.root / 'private/edition-20261217T070000Z-0123abcd.json').write_text(json.dumps(record))
        with patch.object(engines, 'engine_sandbox', return_value=(['true'], {})), \
             patch.object(watch_twitter, 'collect_twitter') as twitter:
            code, codex = self.run_main()
        self.assertEqual(code, 1)
        codex.assert_not_called()
        twitter.assert_not_called()

    def test_locked_run_exits_with_an_error_code(self):
        with (self.root / 'private/run.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with patch.object(engines, 'preflight') as preflight:
                code, codex = self.run_main()
        self.assertEqual(code, 2)
        preflight.assert_not_called()
        codex.assert_not_called()

    def test_edition_is_published_and_the_same_day_is_not_researched_again(self):
        with patch.object(engines, 'preflight'):
            code, codex = self.run_main()
            self.assertEqual((code, codex.call_count), (0, 1))
            page = (self.public / 'index.html').read_text()
            self.assertIn('Example: a new proof', page)
            record = private_files.load(self.root / 'private/latest.json')
            self.assertEqual(sorted(record), ['archive', 'code', 'collection', 'digest', 'generated_at', 'lead_reviews',
                                              'pending_leads', 'window_start'])
            self.assertFalse((self.root / 'private/last_attempt.json').exists())
            self.assertEqual([p.name for p in (self.root / 'private').iterdir() if p.is_dir()], [])
            code, codex = self.run_main()
            self.assertEqual((code, codex.call_count), (0, 0))

    def test_corrupt_twitter_state_publishes_without_x_and_exits_with_an_error_code(self):
        credentials = self.root / 'twitter.json'
        credentials.write_text('{"bearer_token": "FAKE_SECRET"}')
        credentials.chmod(0o600)
        (self.root / 'private/twitter-state.json').write_text('not JSON')
        with patch.object(engines, 'engine_sandbox', return_value=(['true'], {})), \
             patch.object(watch_twitter, 'build_opener') as network:
            code, codex = self.run_main('--twitter-credentials', 'twitter.json')
        self.assertEqual(code, 1)
        network.assert_not_called()
        self.assertEqual(codex.call_count, 1)
        self.assertIn('budget state is unreadable', codex.call_args.args[2])
        self.assertTrue((self.public / 'index.html').is_file())
        self.assertEqual((self.root / 'private/twitter-state.json').read_text(), 'not JSON')

    def test_missing_search_events_and_one_bad_item_do_not_cost_the_edition(self):
        answer = digest()
        answer['items'][0]['limits'] = ' '
        with patch.object(engines, 'preflight'):
            code, codex = self.run_main(answer=answer, events='{"type": "turn.completed"}\n')
        self.assertEqual(code, 0)
        saved = private_files.load(self.root / 'private/latest.json')['digest']
        self.assertEqual((saved['status'], len(saved['items'])), ('ok', 2))
        self.assertIn('omitted from this edition: 1 (invalid', ' '.join(saved['coverage']))
        self.assertIn('shows no web search', ' '.join(saved['coverage']))

    def test_unchanged_archive_pages_are_not_rewritten(self):
        self.save_edition('20261215T070000Z')
        self.save_edition('20261216T070000Z')
        self.assertEqual(aim.main(self.common + ['--render-only']), 0)
        pages = sorted(self.public.rglob('*.html'))
        self.assertEqual(len(pages), 4)
        identity = {page: (page.stat().st_ino, page.stat().st_mtime_ns) for page in pages}
        self.assertEqual(aim.main(self.common + ['--render-only']), 0)
        self.assertEqual({page: (page.stat().st_ino, page.stat().st_mtime_ns) for page in pages}, identity)
        self.save_edition('20261217T070000Z')
        self.assertEqual(aim.main(self.common + ['--render-only']), 0)
        unchanged = [page.name for page in pages
                     if (page.stat().st_ino, page.stat().st_mtime_ns) == identity[page]]
        # The oldest page has the same neighbours; the previous latest gains a link to the new one.
        self.assertEqual(unchanged, ['20261215T070000Z-0123abcd.html'])
        self.assertEqual(len(list(self.public.rglob('*.html'))), 5)
        self.assertEqual(oct((self.public / 'archives/20261217T070000Z-0123abcd.html').stat().st_mode & 0o777),
                         '0o644')

    def test_formulas_get_mathjax_but_dollar_amounts_stay_text(self):
        self.assertEqual(html_pages.tex('about $240 per question, $6,300 to $9,600, $10M'),
                         'about $240 per question, $6,300 to $9,600, $10M')
        self.assertEqual(html_pages.tex('integers $n$ with $0<s<2$ and $n^{1-\\varepsilon}$'),
                         r'integers \(n\) with \(0&lt;s&lt;2\) and \(n^{1-\varepsilon}\)')
        self.assertIn('mathjax', html_pages.with_mathjax('<head></head>' + html_pages.tex('$n$')))
        self.assertNotIn('mathjax', html_pages.with_mathjax('<head></head>' + html_pages.tex('$240 per')))

    def test_sister_sites_are_linked_only_when_found_next_to_the_output(self):
        self.save_edition('20261215T070000Z')
        self.assertEqual(aim.main(self.common + ['--render-only']), 0)
        self.assertNotIn('<div class="watch-sites"', (self.public / 'index.html').read_text())
        (self.base / 'amw').mkdir()
        (self.base / 'amw/index.html').write_text('')
        self.assertEqual(aim.main(self.common + ['--render-only']), 0)
        for path, prefix in (('index.html', '../'), ('browse.html', '../'),
                             ('archives/20261215T070000Z-0123abcd.html', '../../')):
            text = (self.public / path).read_text()
            self.assertIn('<a href="' + prefix + 'amw/" aria-label="AMW" title="arXiv Math Watch"><svg', text)
            self.assertIn('<span role="img" aria-current="page" aria-label="AIM" title="AI &amp; Maths Watch"><svg', text)
            self.assertNotIn('tcw/', text)

    def test_history_keeps_only_the_items_of_the_day(self):
        now = datetime.now(private_files.PARIS)
        first = edition_files.previous_month(now.date())
        answer = digest()
        answer['items'][0]['published_date'] = first.isoformat()
        answer['items'][1]['published_date'] = (first - timedelta(days=1)).isoformat()
        with patch.object(watch_bluesky, 'collect_bluesky', return_value=[]), \
             patch.object(watch_mastodon, 'collect_mastodon', return_value=[]), \
             patch.object(watch_websites, 'check_websites', return_value=(0, [], [])), \
             patch.object(engines, 'run_engine', side_effect=fake_codex(answer)), self.assertLogs(level='INFO'):
            complete = history.bootstrap_month(self.root, max_days=1, now=now)
        self.assertFalse(complete)
        saved = private_files.load(self.root / 'private' / ('edition-' + first.strftime('%Y%m%d') + '-retrospective.json'))
        self.assertEqual([item['title'] for item in saved['digest']['items']], [answer['items'][0]['title']])
        self.assertIn('omitted from this edition: 2 (not dated on this day)', saved['digest']['coverage'][-1])
        self.assertTrue((self.public / 'archives' / saved['archive']).is_file())


if __name__ == '__main__':
    unittest.main()
