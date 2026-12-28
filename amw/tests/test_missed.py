import unittest
from unittest.mock import patch

import amw


def listing(total, *editions):
    """An arXiv listing page: editions are (heading, identifiers)."""
    text = f"<div class='paging'>Total of {total} entries : </div>"
    for heading, ids in editions:
        text += f"<h3>{heading} (showing {len(ids)} of {len(ids)} entries )</h3>"
        for paper in ids:
            text += (f'<a href ="/abs/{paper}" title="Abstract" id="{paper}">arXiv:{paper}</a>'
                     f'<a href="/pdf/{paper}" title="Download PDF">pdf</a>')
    return text.encode()


def api(*ids):
    entries = "".join(f"<entry><id>http://arxiv.org/abs/{paper}v1</id></entry>" for paper in ids)
    return f'<feed xmlns="{amw.NS["a"]}">{entries}</feed>'.encode()


class MissedEditionTests(unittest.TestCase):
    def fetch(self, answers, days, archives=("math",)):
        """Run fetch_missed on given answers; return its result and the addresses asked."""
        asked = []

        def fetch_arxiv(url):
            asked.append(url)
            return answers[len(asked) - 1]

        with patch("amw.fetch_arxiv", fetch_arxiv), patch("time.sleep"):
            return amw.fetch_missed(archives, days), asked

    def test_papers_of_the_missed_day_only(self):
        editions, asked = self.fetch([
            listing(3, ("Wed, 23 Dec 2026", ["2612.00003"]),
                    ("Tue, 22 Dec 2026", ["2612.00002", "math/0601001"]), ("Mon, 21 Dec 2026", ["2612.00001"])),
            listing(1, ("Tue, 22 Dec 2026", ["2612.00002"])),  # cross-listed: read once
            api("2612.00002", "math/0601001"),
        ], ["2026-12-22"], ("math", "stat"))
        self.assertEqual(list(editions), ["2026-12-22"])
        self.assertEqual([amw.paper_id(entry) for entry in editions["2026-12-22"]],
                         ["2612.00002", "math/0601001"])
        self.assertEqual({entry.findtext("arxiv:announce_type", namespaces=amw.NS)
                          for entry in editions["2026-12-22"]}, {"new"})
        self.assertTrue(asked[2].endswith("max_results=2&id_list=2612.00002,math/0601001"))

    def test_holiday_is_absent_and_the_api_is_not_asked(self):
        editions, asked = self.fetch([listing(1, ("Fri, 25 Dec 2026", ["2612.00001"]))], ["2026-12-28"])
        self.assertEqual(editions, {})
        self.assertEqual(len(asked), 1)

    def test_long_listing_is_read_to_the_end_of_the_day(self):
        pages = [listing(9000, ("Wed, 23 Dec 2026", ["2612.00003"]), ("Tue, 22 Dec 2026", ["2612.00002"])),
                 listing(9000, ("Tue, 22 Dec 2026", ["2612.00001"]), ("Mon, 21 Dec 2026", ["2612.00000"])),
                 api("2612.00001", "2612.00002")]
        editions, asked = self.fetch(pages, ["2026-12-22"])
        self.assertEqual(len(editions["2026-12-22"]), 2)
        self.assertIn("skip=2000", asked[1])

    def test_incomplete_answers_are_errors(self):
        with self.assertRaisesRegex(RuntimeError, "could not read the arXiv listing"):
            self.fetch([b"<html>Sorry</html>"], ["2026-12-22"])
        with self.assertRaisesRegex(RuntimeError, "1 of 2 papers"):
            self.fetch([listing(2, ("Tue, 22 Dec 2026", ["2612.00001", "2612.00002"])),
                        api("2612.00001")], ["2026-12-22"])


if __name__ == "__main__":
    unittest.main()
