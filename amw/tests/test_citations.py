import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
import unittest.mock
from unittest.mock import patch

import amw
from site_output import paper_html


class CitationTests(unittest.TestCase):
    FEED = f"""<feed xmlns="{amw.NS['a']}">
        <title>Ariane Mod\u00e9lis's articles on arXiv</title>
        <entry><id>http://arxiv.org/abs/2501.00001v2</id>
            <title>Ultrafilters on $\\omega$-categorical sample lattices: a survey</title></entry>
        <entry><id>http://arxiv.org/abs/2501.00002v1</id><title>Finite models</title></entry>
        <entry><id>http://arxiv.org/abs/2612.00007v1</id>
            <title>A new paper about lattices</title></entry>
    </feed>""".encode()
    PAGES = {
        "2612.00001": "<p>Categorical sample lattices: a survey, in the text only.</p>"
                      '<section class="ltx_bibliography">A. Mod&eacute;lis, Ultrafilters on '
                      "<math>w</math>-<i>categorical Sample Lattices</i>: A survey. 2025.",
        "2612.00002": '<section class="ltx_bibliography">Finite models, arXiv:2501.00002v1; '
                      "not arXiv:12501.00001 nor 2501.000019.",
        "2612.00003": '<section class="ltx_bibliography">Finite models of nothing.',
        # The title inside another title, and the user's name in another reference.
        "2612.00005": '<section class="ltx_bibliography"><ul><li class="ltx_bibitem">B. Other, Notes '
                      "on categorical sample lattices: a survey of open problems.</li>"
                      '<li class="ltx_bibitem">A. Mod&eacute;lis, Other things.</li></ul>',
        "2612.00007": "No bibliography section: A new paper about lattices, 2612.00007.",
    }

    def fetch(self, url):
        if url.endswith(".atom2"):
            return self.FEED
        page = self.PAGES.get(url.rsplit("/", 1)[1])
        if page is None:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return page.encode()

    def test_selected_papers_are_marked(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        path.write_text(json.dumps({
            "categories": [], "bonus_categories": [], "high_keywords": [],
            "medium_keywords": [], "authors": [], "my_author_id": "modelis_a_1",
        }))
        papers = [{"id": f"2612.{number:05}", "cites": []} for number in (1, 2, 3, 4, 5, 7)]
        with patch("amw.fetch_arxiv", side_effect=self.fetch), patch("time.sleep"), \
                patch("sys.stderr") as stderr:
            rules = amw.Selection(path)
            amw.mark_citations(papers, rules)
        self.assertEqual([paper["cites"] for paper in papers], [
            ["Ultrafilters on $\\omega$-categorical sample lattices: a survey"],
            ["Finite models"], [], None, [], [],
        ])
        self.assertEqual(rules.problems, [])
        self.assertEqual(papers[0]["cited_author"], "Ariane Mod\u00e9lis")
        self.assertIn("Citations not checked for 1 of 6 papers", stderr.write.call_args_list[0][0][0])

    def test_page_shows_the_cited_papers(self):
        paper = {"id": "2612.00001", "title": "T", "authors": "A", "author_names": ["A"],
                 "categories": "example.A", "summary": "S", "score": 3,
                 "cited_author": "Ariane Mod\u00e9lis", "cites": ["One <b>", "Two"]}
        self.assertIn('<strong class="meta citation" title="One &lt;b&gt;\nTwo">2 citations</strong>',
                      paper_html(paper))
        self.assertNotIn("Cit", paper_html({**paper, "cites": []}))
        self.assertIn('<span class="meta">Citations not checked</span>',
                      paper_html({**paper, "cites": None}))

    def test_unread_page_is_a_problem_of_the_run(self):
        rules = unittest.mock.Mock(me="A", my_papers=[("2501.00002", "Finite models", "")])
        papers = [{"id": "2612.00002", "cites": []}]
        with patch("amw.fetch_arxiv", side_effect=RuntimeError("no answer")), patch("time.sleep"):
            amw.mark_citations(papers, rules)
        self.assertIsNone(papers[0]["cites"])
        rules.problem.assert_called_once_with(
            "citations not checked for 1 of 1 papers (arXiv pages not read)")


if __name__ == "__main__":
    unittest.main()
