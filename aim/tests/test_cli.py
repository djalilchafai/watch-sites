"""Execution settings must not leak between runs through saved configuration."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from test_twitter import aim
import private_files


class CliTests(unittest.TestCase):
    def test_local_output_target_and_cli_override(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(private_files.RUNTIME_OPTIONS), patch.dict(private_files.TWITTER_OPTIONS):
            base = Path(directory)
            root = base / "private-data"
            root.mkdir()
            (root / "settings.json").write_text('{"output_dir": "../html"}')
            common = ["--private-dir", str(root), "--demo"]
            self.assertEqual(aim.main(common), 0)
            self.assertTrue((base / "html/demo.html").is_file())
            self.assertEqual(aim.main(common + ["--output-dir", str(base / "override")]), 0)
            self.assertTrue((base / "override/demo.html").is_file())
            (root / "settings.json").write_text('{"output_dir": "../preferred"}')
            self.assertEqual(aim.main(common), 0)
            self.assertTrue((base / "preferred/demo.html").is_file())

    def test_command_line_overrides_settings_and_preserves_them(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(private_files.RUNTIME_OPTIONS), patch.dict(private_files.TWITTER_OPTIONS):
            base = Path(directory)
            root = base / 'private-data'
            root.mkdir()
            config = root / 'settings.json'
            old = '{"logs_dir":"/chome/unavailable", "codex_bin":"missing"}\n'
            config.write_text(old)
            common = ['--private-dir', str(root), '--output-dir', str(base / 'html')]
            self.assertEqual(aim.main(common + ['--demo', '--logs-dir', str(base / 'events'),
                                              '--codex-bin', '/custom/codex', '--model', 'chosen',
                                              '--extra-path', '/custom/bin', '--timeout-seconds', '60']), 0)
            self.assertTrue((base / 'html/demo.html').is_file())
            self.assertTrue((base / 'events').is_dir())
            self.assertEqual(private_files.runtime_config(root)['codex_bin'], '/custom/codex')
            self.assertEqual(config.read_text(), old)
            # Without options, the private settings give the values.
            config.write_text('{"codex_bin": "/settings/codex", "twitter": {"credentials": "x.json", "max_posts": 7}}\n')
            self.assertEqual(aim.main(common + ['--init']), 0)
            self.assertEqual(private_files.runtime_config(root)['logs_dir'], 'logs')
            self.assertEqual(private_files.runtime_config(root)['codex_bin'], '/settings/codex')
            self.assertEqual(private_files.runtime_config(root)['extra_path'], [])
            self.assertEqual(private_files.TWITTER_OPTIONS['credentials'], root / 'x.json')
            self.assertEqual((private_files.TWITTER_OPTIONS['max_posts'], private_files.TWITTER_OPTIONS['budget_cents']), (7, 500))

    def test_settings_twitter_and_type_errors(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(private_files.RUNTIME_OPTIONS), patch.dict(private_files.TWITTER_OPTIONS):
            base = Path(directory)
            root = base / 'private-data'
            root.mkdir(mode=0o700)
            settings = root / 'settings.json'
            common = ['--private-dir', str(root), '--output-dir', str(base / 'html'), '--demo']
            settings.write_text('{"twitter": {"credentials": "x.json", "monthly_budget_cents": 200}}')
            self.assertEqual(aim.main(common), 0)
            self.assertEqual(private_files.TWITTER_OPTIONS['credentials'], root / 'x.json')
            self.assertEqual(private_files.TWITTER_OPTIONS['budget_cents'], 200)
            self.assertEqual(aim.main(common + ['--twitter-monthly-budget', '300']), 0)
            self.assertEqual(private_files.TWITTER_OPTIONS['budget_cents'], 300)
            for bad in ('{"twitter": {"credentials": 1}}', '{"timeout_seconds": "60"}',
                        '{"extra_path": "/bin"}', '{"twitter": []}', '{"twitter": {"max_posts": 2}}'):
                settings.write_text(bad)
                with self.assertRaises(SystemExit), patch('sys.stderr'):
                    aim.main(common)

    def test_removed_options_and_older_config_json_are_refused(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(private_files.RUNTIME_OPTIONS), patch.dict(private_files.TWITTER_OPTIONS), patch('sys.stderr'):
            base = Path(directory)
            root = base / 'private-data'
            root.mkdir(mode=0o700)
            (root / 'config.json').write_text('{"output_dir": "../html"}')
            self.assertEqual(aim.main(['--private-dir', str(root), '--demo']), 1)
            self.assertFalse((base / 'html').exists())
            for old in (['--root', str(root)], ['--private-dir', str(root), '--refresh'],
                        ['--private-dir', str(root), '--rebuild-html'],
                        ['--private-dir', str(root), '--init', '--migrate-from', str(base)],
                        ['--private-dir', str(root), '--twitter-token-file', 'x']):
                with self.assertRaises(SystemExit):
                    aim.main(old)

    def test_initialization_does_not_create_configuration_json(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(private_files.RUNTIME_OPTIONS), patch.dict(private_files.TWITTER_OPTIONS):
            base = Path(directory)
            root = base / 'private-data'
            self.assertEqual(aim.main(['--init', '--private-dir', str(root),
                                       '--output-dir', str(base / 'html')]), 0)
            self.assertFalse((root / 'config.json').exists())
