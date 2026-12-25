import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "aim-cron.sh"


class CronWrapperTests(unittest.TestCase):
    def test_requires_private_directory(self):
        result = subprocess.run([str(SCRIPT)], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("usage: aim-cron.sh PRIVATE_DIR", result.stderr)

    def test_publishes_demo_to_output_dir_from_settings(self):
        with tempfile.TemporaryDirectory() as work:
            private = Path(work) / "aim-private"
            private.mkdir(mode=0o700)
            (private / "settings.json").write_text(
                (ROOT / "settings.example.json").read_text(encoding="utf-8"), encoding="utf-8")
            result = subprocess.run([str(SCRIPT), str(private), "--demo"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.startswith("AIM refresh "))
            target = private / json.loads((ROOT / "settings.example.json").read_text())["output_dir"]
            self.assertTrue((target / "demo.html").resolve().is_file())


if __name__ == "__main__":
    unittest.main()
