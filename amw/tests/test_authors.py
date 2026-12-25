import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
import unittest.mock
from unittest.mock import patch

import amw


class FollowedIdentifierTests(unittest.TestCase):
    FEED = f"""<feed xmlns="{amw.NS['a']}">
        <title>Ariane Mod\u00e9lis's articles on arXiv</title>
        <entry><id>http://arxiv.org/abs/2612.00002v3</id></entry>
        <entry><id>http://arxiv.org/abs/math/0406218v1</id></entry>
    </feed>""".encode()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        path.write_text(json.dumps({
            "categories": [], "bonus_categories": [], "high_keywords": [],
            "medium_keywords": [], "authors": ["Nils Axiomer"], "author_ids": ["modelis_a_1"],
        }))
        with patch("amw.fetch_arxiv", return_value=self.FEED) as fetch, patch("time.sleep"):
            self.rules = amw.Selection(path)
        fetch.assert_called_once_with("https://arxiv.org/a/modelis_a_1.atom2")

    def test_identifier_gives_the_papers_and_the_name(self):
        followed = self.rules.followed_authors
        self.assertEqual(followed("A. Modelis, N. Axiomer", "2612.00001"),
                         ["Nils Axiomer", "Ariane Mod\u00e9lis"])
        self.assertEqual(followed("Another Spelling", "2612.00002"), ["Ariane Mod\u00e9lis"])
        self.assertEqual(followed("Another Spelling", "math/0406218"), ["Ariane Mod\u00e9lis"])
        self.assertEqual(followed("Another Spelling", "2612.00003"), [])

    def test_given_name_in_full_or_abbreviated(self):
        pattern = amw.author_pattern("Ariane Mod\u00e9lis")
        for authors in ("Ariane Modelis", "A. Modelis", "A Modelis", "Ar. Modelis",
                        "Nils Axiomer, Ariane B. Mod\u00e9lis", "A.-B. Modelis"):
            self.assertTrue(pattern.search(amw.normalize(authors)), authors)
        for authors in ("Arthur Modelis", "Anna Modelis", "Ariane Axiomer", "Marc A. Modelis",
                        "Nils Axiomer, Marc A. Modelis"):
            self.assertFalse(pattern.search(amw.normalize(authors)), authors)

    def test_compound_given_names_and_middle_initials(self):
        pattern = amw.author_pattern("Jean-Luc Th\u00e9or\u00e8me")
        for authors in ("Jean-Luc Theoreme", "J.-L. Theoreme", "J.L. Theoreme", "J. Theoreme",
                        "Jean Luc Theoreme", "A. B, J-L Theoreme"):
            self.assertTrue(pattern.search(amw.normalize(authors)), authors)
        for authors in ("Julie Theoreme", "Luc Theoreme", "Jeanne Theoreme"):
            self.assertFalse(pattern.search(amw.normalize(authors)), authors)
        pattern = amw.author_pattern("Nils A. Axiomer")
        for authors in ("Nils Axiomer", "N. Axiomer", "Nils A. Axiomer", "N. B. Axiomer"):
            self.assertTrue(pattern.search(amw.normalize(authors)), authors)
        pattern = amw.author_pattern("Ariane de la Vall\u00e9e")
        self.assertTrue(pattern.search(amw.normalize("A. de la Vall\u00e9e")))
        self.assertFalse(pattern.search(amw.normalize("A. Vall\u00e9e")))

    def test_unreachable_identifier_is_skipped_and_the_run_fails_after_the_digest(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        path.write_text(json.dumps({
            "categories": [], "bonus_categories": [], "high_keywords": [],
            "medium_keywords": [], "authors": ["Nils Axiomer"], "author_ids": ["modelis_a_1"],
        }))
        with patch("amw.fetch_arxiv", side_effect=RuntimeError("no answer")), \
                patch("amw.fetch_entries", return_value=([], [])), \
                patch("sys.argv", ["amw.py", "--config", str(path), "--stdout"]), \
                patch("sys.stdout") as stdout, patch("sys.stderr") as stderr, \
                self.assertRaises(SystemExit) as stop:
            amw.main()
        self.assertEqual(stop.exception.code, 1)
        self.assertIn("No highly relevant papers today.", stdout.write.call_args_list[-2][0][0])
        self.assertIn("incomplete run: followed author modelis_a_1 skipped (no answer)",
                      stderr.write.call_args_list[-1][0][0])


class FetchTests(unittest.TestCase):
    def test_retries_after_a_temporary_error(self):
        busy = urllib.error.HTTPError("https://arxiv.org/x", 503, "Busy", {}, io.BytesIO())
        answer = unittest.mock.MagicMock()
        answer.__enter__.return_value.read.return_value = b"feed"
        with patch("urllib.request.urlopen", side_effect=[busy, answer]) as urlopen, \
                patch("time.sleep") as sleep, patch("sys.stderr"):
            self.assertEqual(amw.fetch_arxiv("https://arxiv.org/x"), b"feed")
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once()

    def test_missing_page_is_not_retried(self):
        missing = urllib.error.HTTPError("https://arxiv.org/x", 404, "Not Found", {}, None)
        with patch("urllib.request.urlopen", side_effect=missing) as urlopen:
            with self.assertRaises(urllib.error.HTTPError):
                amw.fetch_arxiv("https://arxiv.org/x")
        self.assertEqual(urlopen.call_count, 1)

    def test_paper_identifiers_of_both_feeds(self):
        for text in ("oai:arXiv.org:2612.00002v1", "http://arxiv.org/abs/2612.00002v3"):
            entry = amw.ET.fromstring(f'<entry xmlns="{amw.NS["a"]}"><id>{text}</id></entry>')
            self.assertEqual(amw.paper_id(entry), "2612.00002")


if __name__ == "__main__":
    unittest.main()
