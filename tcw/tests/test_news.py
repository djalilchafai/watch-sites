import unittest

import dashboard
import news


def page(layers=("partial", "untouched"), library=1200, report="2026-12-20", state="open", merged=(), waiting=()):
    """The two sections read by news.py, as the dashboard writes them."""
    entry = {"title": "Mine & yours", "upstream": "TauCetiRoadmap/Topic", "status": None, "due": None,
             "submissions": [{"number": 4, "title": "Four", "state": state}],
             "detail": {"glance": "Begun.", "report": report, "frontier": [],
                        "layers": [(f"Layer {n}: `x`", value) for n, value in enumerate(layers)],
                        "activity": {"total": library, "open": 1, "last": "2026-12-28"}}}
    recent = {"categories": ["math.PR"],
              "merged": [{"id": f"TauCetiRoadmap/{name}", "title": name, "arxiv": "math.PR", "date": "2026-12-28",
                          "layers": 2, "unassessed": 2, "done": 0, "partial": 0} for name in merged],
              "proposals": None if waiting is None else
              [{"number": n, "url": f"{dashboard.ROADMAP_PULLS}/{n}", "title": f"Plan <{n}>", "topics": ["math.PR"],
                "date": "2026-12-28"} for n in waiting]}
    return dashboard.personal_section([entry], {}, False, []) + dashboard.recent_section(recent)


class NewsTests(unittest.TestCase):
    def news(self, old, new, previous="2026-12-28"):
        line = news.news_line(page(**new), page(**old), "2026-12-29", previous)
        return news.text(line)

    def test_followed_roadmaps(self):
        self.assertEqual(
            self.news({}, dict(layers=("done", "partial"), library=1202, report="2026-12-28", state="merged")),
            "Since yesterday Mine & yours 1 layer now done, 1 layer started, 2 new library PRs, new report, #4 merged")

    def test_new_roadmaps_are_named_up_to_three(self):
        text = self.news(dict(merged=["A"], waiting=[1]), dict(merged=["A", "B"], waiting=[1, 2, 3, 5, 6]))
        self.assertIn("1 roadmap merged B", text)
        self.assertRegex(text, r"4 roadmaps proposed (Plan <\d>[ ,]*){3} and 1 more$")

    def test_a_day_without_change_says_so_and_gives_the_date_after_a_gap(self):
        self.assertEqual(self.news({}, {}, "2026-12-25"), "Since 25 Dec 2026 No change in my roadmaps and categories.")

    def test_missing_data_is_not_a_change(self):
        self.assertIn("No change", self.news(dict(waiting=None), dict(waiting=[1, 2])))
        self.assertIn("No change", self.news(dict(layers=(), library=0), {}))
        self.assertEqual(news.news_line("", page(), "2026-12-29", "2026-12-28"), "")

    def test_the_line_is_above_the_followed_roadmaps(self):
        text = news.with_news(page(), page(), "2026-12-29", "2026-12-28")
        self.assertLess(text.index("Since yesterday"), text.index('<section id="personal"'))


if __name__ == "__main__":
    unittest.main()
