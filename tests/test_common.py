from datetime import date, datetime
import os
from pathlib import Path
import stat
import tempfile
import unittest

import watch_common as common


class CommonTests(unittest.TestCase):
    def test_english_dates_ignore_the_locale(self):
        self.assertEqual(common.english_date("2026-12-05"), "5 Dec 2026")
        self.assertEqual(common.english_date(date(2026, 1, 31)), "31 Jan 2026")
        self.assertEqual(common.english_date(datetime(2026, 7, 4, 8, 0)), "4 Jul 2026")

    def test_each_site_has_its_icon_and_source_link(self):
        for site in ("aim", "amw", "tcw"):
            uri, head, brand = common.icon(site)
            self.assertTrue(uri.startswith("data:image/png;base64,"))
            self.assertIn(uri, head)
            self.assertIn(uri, brand)
            self.assertIn(f'{common.SOURCE}/tree/main/{site}"', common.source_link(site))
        self.assertEqual(common.icon("absent"), ("", "", ""))

    def test_sister_sites_are_linked_only_when_published_next_to_each_other(self):
        with tempfile.TemporaryDirectory() as work:
            here = Path(work) / "tcw"
            self.assertEqual(common.watch_sites(here, "tcw", "../"), "")
            (Path(work) / "aim").mkdir()
            (Path(work) / "aim" / "index.html").write_text("")
            links = common.watch_sites(here, "tcw", "../../")
            self.assertIn('<a href="../../aim/" title="AI &amp; Maths Watch">AIM</a>', links)
            self.assertIn('<span aria-current="page" title="Tau Ceti Watch">TCW</span>', links)
            self.assertNotIn("AMW", links)

    def test_atomic_write_sets_the_mode_and_leaves_an_unchanged_file_alone(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "deep" / "page.html"
            self.assertTrue(common.atomic_write(path, "é"))
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            os.utime(path, (1, 1))
            self.assertFalse(common.atomic_write(path, "é", 0o644))
            self.assertEqual(path.stat().st_mtime, 1)
            self.assertTrue(common.atomic_write(path, "e", 0o644))
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)
            self.assertEqual(path.read_text(encoding="utf-8"), "e")
            self.assertEqual([p.name for p in path.parent.iterdir()], ["page.html"])
