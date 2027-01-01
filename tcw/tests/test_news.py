from datetime import date
import re
import unittest

import dashboard
import news
from watch_common import english_date


def page(layers=("partial", "untouched"), library=1200, report="2026-12-20", state="open", merged=(), waiting=(), earlier=()):
    """The two sections read by news.py, as the dashboard writes them."""
    entry = {"title": "Mine & yours", "upstream": "TauCetiRoadmap/Topic", "status": None, "due": None,
             "submissions": [{"number": 4, "title": "Four", "state": state}],
             "detail": {"report": report,
                        "layers": [(f"Layer {n}: `x`", value) for n, value in enumerate(layers)],
                        "activity": {"total": library, "open": 1, "last": "2026-12-28"}}}
    recent = {"categories": ["math.PR"],
              "merged": [{"id": f"TauCetiRoadmap/{name}", "title": name, "arxiv": "math.PR", "date": "2026-12-28",
                          "layers": 2, "unassessed": 2, "done": 0, "partial": 0} for name in merged],
              "proposals": None if waiting is None else
              [{"number": n, "url": f"{dashboard.ROADMAP_PULLS}/{n}", "title": f"Plan <{n}>", "topics": ["math.PR"],
                "date": "2026-12-28"} for n in waiting]}
    return dashboard.personal_section([entry], {}, False, [], earlier) + dashboard.recent_section(recent, earlier)


class NewsTests(unittest.TestCase):
    TODAY = english_date(date.today())

    def change(self, new, *old):
        """The last change of the roadmap, shown in its row, given its previous editions, latest first."""
        earlier = [(f"2026-01-0{9 - n}", news.facts(page(**edition))) for n, edition in enumerate(old)]
        row = re.search(r'<span class="rm-change.*?</span>', page(earlier=earlier, **new))
        return news.text(row[0]) if row else ""

    def test_changes_since_the_previous_edition(self):
        self.assertEqual(
            self.change(dict(layers=("done", "partial"), library=1202, report="2026-12-28", state="merged"), {}),
            f"1 layer now done, 1 layer started, +2 PRs merged, #4 merged {self.TODAY}")
        self.assertEqual(self.change(dict(report="2026-12-28"), {}), f"new report {self.TODAY}")

    def test_an_older_change_keeps_its_date(self):
        self.assertEqual(self.change(dict(library=1201), dict(library=1201), dict(library=1201), {}),
                         "+1 PR merged 8 Jan 2026")

    def test_missing_data_is_not_a_change(self):
        self.assertEqual(self.change({}), "")
        self.assertEqual(self.change({}, dict(layers=(), library=0)), "")

    def test_library_count_of_editions_before_2027(self):
        self.assertEqual(news.roadmap_facts("<p><strong>Library PRs</strong> 1,201 (2 open)</p>")["library"], 1201)
        self.assertEqual(news.roadmap_facts(page())["library"], 1200)

    def test_new_roadmaps_are_counted_beside_the_totals(self):
        earlier = [("2026-01-09", news.facts(page(merged=["A"], waiting=[1])))]
        new = dict(merged=["A", "B"], waiting=[1, 2, 3])
        self.assertIn("2 merged (1 new) · 3 waiting (2 new)", page(earlier=earlier, **new))
        self.assertIn("<strong>2 merged · 3 waiting</strong>", page(**new))
        self.assertIn("3 waiting</strong>", page(earlier=[("2026-01-09", news.facts(page(waiting=None)))], **new))


if __name__ == "__main__":
    unittest.main()
