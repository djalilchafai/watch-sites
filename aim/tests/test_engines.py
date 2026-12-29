"""The research engines: Codex and Claude Code, in the same sandbox, without any paid call."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from test_twitter import aim
import digests
import engines
import private_files


class ClaudeEngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / 'home'
        self.home.mkdir()
        self.work = self.base / 'work'
        self.work.mkdir()
        self.config = dict(private_files.RUNTIME_OPTIONS, engine='claude', claude_bin='claude', extra_path=[])
        environment = {'PATH': '/usr/bin', 'HOME': str(self.home), 'CLAUDE_CODE_OAUTH_TOKEN': 'FAKE',
                       'OPENAI_API_KEY': 'NOT_FOR_CLAUDE', 'TWITTER_BEARER': 'FAKE_SECRET'}
        for patcher in (patch.dict(os.environ, environment, clear=True),
                        patch.object(Path, 'home', return_value=self.home)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def sandbox(self):
        with patch.object(shutil, 'which', side_effect=lambda name, path=None: (
                '/usr/bin/bwrap' if name == 'bwrap' else '/usr/bin/' + name)):
            return engines.engine_sandbox(self.config, self.work)

    def test_own_state_directory_not_the_persons_claude_directory(self):
        command, environment = self.sandbox()
        state = self.home / '.local/state/aim/claude'
        writable = [command[i + 1] for i, word in enumerate(command) if word == '--bind']
        self.assertEqual(writable, [str(state), str(self.work)])
        self.assertTrue(state.is_dir())
        self.assertEqual(oct(state.stat().st_mode & 0o777), '0o700')
        self.assertNotIn(str(self.home / '.claude'), command)
        self.assertEqual(environment['CLAUDE_CONFIG_DIR'], str(state))
        self.assertEqual(environment['CLAUDE_CODE_OAUTH_TOKEN'], 'FAKE')
        self.assertNotIn('OPENAI_API_KEY', environment)
        self.assertNotIn('TWITTER_BEARER', environment)
        self.assertEqual(command[-1], '/usr/bin/claude')

    def test_web_tools_only_and_schema_on_the_command_line(self):
        command = engines.engine_command(self.config, self.work, digests.SCHEMA)
        self.assertEqual(command[command.index('--tools') + 1], 'WebSearch,WebFetch')
        self.assertEqual(command[command.index('--permission-mode') + 1], 'dontAsk')
        self.assertIn('--strict-mcp-config', command)
        self.assertEqual(json.loads(command[command.index('--json-schema') + 1]), digests.SCHEMA)
        self.assertNotIn('-', command)

    def test_structured_output_from_the_result_event(self):
        events = self.work / 'events.jsonl'
        answer = {'status': 'no_news'}
        events.write_text('\n'.join(json.dumps(e) for e in [
            {'type': 'system', 'subtype': 'init'},
            {'type': 'result', 'subtype': 'success', 'is_error': False, 'structured_output': answer},
            {'type': 'system', 'subtype': 'task_notification'}]) + '\n')
        self.assertEqual(engines.claude_response(events), answer)
        for result in ({'subtype': 'success', 'is_error': True, 'structured_output': answer},
                       {'subtype': 'error_max_structured_output_retries', 'is_error': True},
                       {'subtype': 'success', 'is_error': False, 'result': '{"status": "ok"}'}):
            events.write_text(json.dumps(dict(result, type='result')) + '\n')
            with self.subTest(result=result), self.assertRaises(RuntimeError):
                engines.claude_response(events)

    def test_web_search_results_of_both_engines(self):
        events = self.work / 'events.jsonl'
        claude = [
            {'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'id': 's1', 'name': 'WebSearch', 'input': {'query': 'Lean'}},
                {'type': 'tool_use', 'id': 'f1', 'name': 'WebFetch', 'input': {'url': 'https://example.org/'}}]}},
            {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 's1', 'content': 'x'}]},
             'tool_use_result': {'query': 'Lean', 'results': [
                 {'tool_use_id': 's1', 'content': [{'title': 'Mathlib release', 'url': 'https://example.org/a'}]},
                 'A text summary']}},
            {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'f1', 'content': 'page'}]},
             'tool_use_result': {'url': 'https://example.org/', 'code': 200}}]
        events.write_text('\n'.join(json.dumps(e) for e in claude) + '\n')
        self.assertEqual(engines.web_search_results(events), [{'title': 'Mathlib release', 'url': 'https://example.org/a'}])
        self.assertEqual(engines.web_search_results(events, any_search=True), [True])
        codex = {'type': 'item.completed', 'item': {'type': 'web_search', 'results': [
            {'url': 'https://example.org/b', 'title': 'B'}]}}
        events.write_text(json.dumps(codex) + '\n')
        self.assertEqual(engines.web_search_results(events), [{'url': 'https://example.org/b', 'title': 'B'}])
        events.write_text(json.dumps({'type': 'result'}) + '\n')
        self.assertEqual(engines.web_search_results(events, any_search=True), [])

    def test_engine_choice_on_the_command_line_and_in_settings(self):
        with self.assertRaises(SystemExit):
            aim.main(['--private-dir', str(self.base), '--engine', 'gemini', '--list-sources'])


if __name__ == '__main__':
    unittest.main()
