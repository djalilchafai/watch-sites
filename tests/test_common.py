from datetime import date, datetime
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request

import watch_common as common


class CommonTests(unittest.TestCase):
    def test_english_dates_ignore_the_locale(self):
        self.assertEqual(common.english_date("2026-12-05"), "5 Dec 2026")
        self.assertEqual(common.english_date(date(2026, 1, 31)), "31 Jan 2026")
        self.assertEqual(common.english_date(datetime(2026, 7, 4, 8, 0)), "4 Jul 2026")

    def test_tab_titles_are_alike_on_the_three_sites(self):
        self.assertEqual(common.page_title("aim", "28 Dec 2026"), "AIM – AI &amp; Maths Watch – 28 Dec 2026")
        self.assertEqual(common.page_title("amw", "Archives"), "AMW – arXiv Math Watch – Archives")
        self.assertEqual(common.page_title("tcw"), "TCW – Tau Ceti Watch")

    def test_a_saved_page_gets_the_current_title_and_icon(self):
        page = '<head><link rel="icon" href="old"><title>Old</title></head><title>kept</title>'
        self.assertEqual(common.refresh_head(page, "tcw", "1 Jan 2026"),
                         f"<head>{common.icon('tcw')[1]}<title>TCW – Tau Ceti Watch – 1 Jan 2026</title></head><title>kept</title>")

    def test_a_page_names_the_commit_of_its_code(self):
        with patch.object(common.subprocess, "run") as run:
            for status, expected in (("", "bb45fd3, 28 Dec 2026"), (" M aim/aim.py", "bb45fd3, 28 Dec 2026, modified")):
                run.side_effect = [Mock(stdout="bb45fd3 2026-12-28\n"), Mock(stdout=status)]
                self.assertEqual(common.code_version.__wrapped__(), expected)
            run.side_effect = FileNotFoundError("git")
            self.assertEqual(common.code_version.__wrapped__(), "")
        self.assertEqual(common.code_stamp("bb45fd3, 28 Dec 2026"), " · Code bb45fd3, 28 Dec 2026")
        self.assertEqual(common.code_stamp(""), "")

    def test_the_github_token_is_optional_and_sent_only_to_the_api(self):
        with tempfile.TemporaryDirectory() as work, patch.dict(os.environ, {"XDG_CONFIG_HOME": work}, clear=False):
            os.environ.pop("GITHUB_TOKEN", None)
            self.assertEqual(common.github_token(), "")
            request = common.github_authorize(Request("https://api.github.com/orgs/a/events"))
            self.assertFalse(request.has_header("Authorization"))
            path = Path(work) / "watch-sites" / "github-token"
            path.parent.mkdir()
            path.write_text("secret\n")
            path.chmod(0o644)
            self.assertEqual(common.github_token(), "")
            path.chmod(0o600)
            self.assertEqual(common.github_token(), "secret")
            api = common.github_authorize(Request("https://api.github.com/orgs/a/events"))
            self.assertEqual(api.unredirected_hdrs, {"Authorization": "Bearer secret"})
            self.assertEqual(api.headers, {})
            other = common.github_authorize(Request("https://raw.githubusercontent.com/a/b/main/x"))
            self.assertFalse(other.has_header("Authorization"))
            with patch.dict(os.environ, {"GITHUB_TOKEN": "from-env"}):
                self.assertEqual(common.github_token(), "from-env")

    def test_each_site_has_its_icon_and_source_link(self):
        for site in ("aim", "amw", "tcw"):
            uri, head = common.icon(site)
            self.assertTrue(uri.startswith("data:image/png;base64,"))
            self.assertIn(uri, head)
            self.assertIn('<svg class="brand-icon"', common.logo(site))
            self.assertIn('class="turn"', common.logo(site))
            self.assertIn(f'{common.SOURCE}/tree/main/{site}"', common.source_link(site))
        self.assertEqual(common.icon("absent"), ("", ""))

    def test_sister_sites_are_linked_only_when_published_next_to_each_other(self):
        with tempfile.TemporaryDirectory() as work:
            here = Path(work) / "tcw"
            self.assertEqual(common.watch_sites(here, "tcw", "../"), "")
            (Path(work) / "aim").mkdir()
            (Path(work) / "aim" / "index.html").write_text("")
            links = common.watch_sites(here, "tcw", "../../")
            self.assertIn('<a href="../../aim/" aria-label="AIM" title="AI &amp; Maths Watch"><svg', links)
            self.assertIn('<span role="img" aria-current="page" aria-label="TCW" title="Tau Ceti Watch"><svg', links)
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
