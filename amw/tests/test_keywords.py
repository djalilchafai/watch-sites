import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import amw
from keywords import phrases, weighted_keywords


def feed(papers):
    entries = "".join(f"<entry><title>{title}</title><summary>{summary}</summary></entry>"
                      for title, summary in papers)
    return f'<feed xmlns="{amw.NS["a"]}">{entries}</feed>'.encode()


PAPERS = [
    ("Ultrafilters on sample lattices", "We study sample lattices and their finite models."),
    ("A note on sample lattices", "Every sample lattice of dimension $n$ is a finite model."),
    ("Sample-lattices again", "The finite model of a sample lattice; no deep ultrafilter here."),
]


# Background papers that share no phrase with the tests.
OTHERS = ["unrelated"] * 199


class KeywordTests(unittest.TestCase):
    def test_phrases_stop_at_stopwords_formulas_and_punctuation(self):
        found = {form for _, form in phrases("the free energy of $n$ coulomb gases, at low heat")}
        self.assertEqual(found, {"free energy", "coulomb gases", "low heat"})

    def test_weights_count_papers_and_merge_plurals(self):
        texts = ["sample lattices and sample lattices", "a sample lattice", "one lattice"]
        self.assertEqual(weighted_keywords(texts, OTHERS), ([], [("sample lattice", 2)]))

    def test_levels_follow_the_share_of_papers(self):
        texts = ["free energy"] * 4 + ["coulomb gas"] * 2 + ["heat kernel"] + ["other"] * 33
        self.assertEqual(weighted_keywords(texts, OTHERS),
                         ([("free energy", 4)], [("coulomb gas", 2)]))

    def test_phrases_frequent_in_the_background_are_not_keywords(self):
        texts = ["free energy and coulomb gas and heat kernel"] * 4 + ["other"] * 16
        background = (["free energy"] * 20 + ["coulomb gas"] * 3 + ["unrelated"] * 177)
        # Shares: 20% of the papers; 10%, 1.5% and 0% of the background.
        self.assertEqual(weighted_keywords(texts, background),
                         ([("heat kernel", 4)], [("coulomb gas", 4)]))

    def test_fragments_of_longer_phrases_are_dropped(self):
        texts = ["space time white noise", "space time white noise", "white noise", "space time",
                 "navier stokes equations", "the navier stokes equation"]
        self.assertEqual(weighted_keywords(texts, OTHERS),
                         ([("space time", 3), ("white noise", 3)], [("navier stokes", 2)]))


class AutomaticModeTests(unittest.TestCase):
    def settings(self, **values):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        path.write_text(json.dumps({"categories": ["example.A"], "bonus_categories": [],
                                    "authors": ["Léa Rivière"], **values}))
        path.chmod(0o600)
        return path

    def selection(self, path, content=feed(PAPERS)):
        def answer(url):
            if "api/query" not in url:
                return content
            self.assertIn("search_query=cat%3Aexample.A", url)
            return feed([("Unrelated", "Nothing in common.")] * 199)

        with patch("amw.fetch_arxiv", side_effect=answer) as fetch, patch("time.sleep"), \
                patch("sys.stderr"):
            rules = amw.Selection(path)
        return rules, fetch

    def test_first_run_writes_the_keywords_to_the_settings(self):
        path = self.settings(my_author_id="modelis_a_1")
        rules, fetch = self.selection(path)
        fetch.assert_any_call("https://arxiv.org/a/modelis_a_1.atom2")
        self.assertEqual(fetch.call_count, 2)
        written = json.loads(path.read_text())
        self.assertEqual(written["high_keywords"], ["finite model", "sample lattice"])
        self.assertEqual(written["medium_keywords"], [])
        self.assertEqual(written["authors"], ["Léa Rivière"])
        self.assertIn("Léa Rivière", path.read_text())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual([path.name], [item.name for item in path.parent.iterdir()])
        score, high_hits, _ = amw.score_paper("Finite models", "On sample lattices.", [], rules)
        self.assertEqual((score, high_hits), (3, ["finite model", "sample lattice"]))

    def test_score_counts_as_the_readme_says(self):
        rules, _ = self.selection(self.settings(
            high_keywords=["aaa", "bbb", "ccc", "ddd"], medium_keywords=["xxx", "yyy", "zzz"],
            bonus_categories=["math.LO"]))
        for text, categories, expected in (
                ("", [], 0), ("aaa", [], 2), ("aaa aaa", [], 2), ("aaa bbb", [], 3),
                ("aaa bbb ccc", [], 4), ("aaa bbb ccc ddd", [], 4),
                ("xxx", [], 1), ("xxx yyy", [], 2), ("xxx yyy zzz", [], 2),
                ("", ["math.LO"], 1), ("aaa xxx", ["math.LO"], 4),
                ("aaa bbb ccc xxx yyy", ["math.LO"], 5)):
            with self.subTest(text=text, categories=categories):
                self.assertEqual(amw.score_paper(text, "", categories, rules)[0], expected)

    def test_later_runs_keep_the_written_keywords(self):
        path = self.settings(my_author_id="modelis_a_1", high_keywords=["decidab*"],
                             medium_keywords=[])
        before = path.read_text()
        rules, fetch = self.selection(path)
        self.assertEqual(path.read_text(), before)
        self.assertEqual([word for word, _ in rules.high], ["decidab*"])

    def test_keyword_lists_are_required_without_my_author_id(self):
        with self.assertRaisesRegex(ValueError, "high_keywords"):
            amw.Selection(self.settings())

    def test_unknown_or_malformed_identifier(self):
        missing = urllib.error.HTTPError("https://arxiv.org/a/x.atom2", 404, "Not Found", {}, None)
        path = self.settings(my_author_id="modelis_a_1")
        before = path.read_text()
        with patch("amw.fetch_arxiv", side_effect=missing):
            with self.assertRaisesRegex(ValueError, "no public author identifier modelis_a_1"):
                amw.Selection(path)
        with self.assertRaisesRegex(ValueError, "not an arXiv author identifier"):
            amw.Selection(self.settings(my_author_id="../x"))
        with self.assertRaisesRegex(ValueError, "no paper"):
            self.selection(path, content=feed([]))
        self.assertEqual(path.read_text(), before)

    def test_unreachable_identifier_with_keywords_only_loses_the_citations(self):
        path = self.settings(my_author_id="modelis_a_1", high_keywords=[], medium_keywords=[])
        with patch("amw.fetch_arxiv", side_effect=RuntimeError("no answer")), patch("sys.stderr"):
            rules = amw.Selection(path)
        self.assertEqual(rules.problems, ["citations not checked (no answer)"])
        self.assertEqual(rules.my_papers, [])


if __name__ == "__main__":
    unittest.main()
