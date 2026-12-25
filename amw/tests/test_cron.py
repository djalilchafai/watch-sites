import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "amw-cron.sh"


class CronWrapperTests(unittest.TestCase):
    def test_requires_private_directory(self):
        result = subprocess.run([str(SCRIPT)], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("usage: amw-cron.sh PRIVATE_DIR", result.stderr)

    def test_passes_private_settings_and_options(self):
        with tempfile.TemporaryDirectory() as work:
            result = subprocess.run([str(SCRIPT), work, "--help"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("AMW refresh "))
        self.assertIn("--stdout", result.stdout)


if __name__ == "__main__":
    unittest.main()
