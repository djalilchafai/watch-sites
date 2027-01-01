import datetime as dt
import json
import re
from functools import partial
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import xml.etree.ElementTree as ET

import amw
import site_output
from site_output import paper_html, publish


CATEGORIES = ("example.A", "example.B", "example.C", "example.D")


def entry(category, day, number=1):
    return ET.fromstring(rf"""
        <entry xmlns="{amw.NS['a']}" xmlns:arxiv="{amw.NS['arxiv']}" xmlns:dc="{amw.NS['dc']}">
            <id>oai:arXiv.org:2612.{number:05}v1</id>
            <title>Sample topic &amp; test subject &lt;script&gt;</title>
            <summary>A &lt; B</summary>
            <published>{day}T00:00:00-05:00</published>
            <dc:creator>Émile de la Vall\'ee, Léa Rivi\`ere</dc:creator>
            <category term="{category}"/>
            <arxiv:announce_type>new</arxiv:announce_type>
        </entry>
    """)


class PublicationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.output = root / "site"
        config = root / "settings.json"
        config.write_text(json.dumps({
            "categories": CATEGORIES,
            "bonus_categories": [],
            "high_keywords": ["sample topic", "test subject"],
            "medium_keywords": [],
            "authors": [],
        }))
        self.select = partial(amw.select_papers, rules=amw.Selection(config))

    def publish(self, entries, failed=(), missed=lambda days: {}):
        with patch("sys.stdout"):
            publish(self.output, lambda: (entries, failed), self.select, missed)

    def test_latest_edition_and_archives(self):
        entries = [entry(category, "2026-12-15", number)
                   for number, category in enumerate(CATEGORIES, start=1)]
        entries.append(entry("example.Out", "2026-12-15", 5))
        self.publish(entries)
        self.publish([entry(CATEGORIES[1], "2026-12-16", 6)])

        home = (self.output / "index.html").read_text()
        archive = (self.output / "archives/2026-12-15.html").read_text()
        latest = (self.output / "archives/2026-12-16.html").read_text()
        listing = (self.output / "archives/index.html").read_text()
        self.assertIn("<title>AMW – arXiv Math Watch – 16 Dec 2026</title>", home)
        self.assertIn("<title>AMW – arXiv Math Watch – 15 Dec 2026</title>", archive)
        self.assertIn("<title>AMW – arXiv Math Watch – Archives</title>", listing)
        for document, day in ((home, "2026-12-16"), (archive, "2026-12-15")):
            nav = document.split('<nav aria-label="Navigation">', 1)[1].split("</nav>", 1)[0]
            label = {"2026-12-16": "16 Dec 2026", "2026-12-15": "15 Dec 2026"}[day]
            self.assertIn(f'<time class="edition-date" datetime="{day}">{label}</time>', nav)
        self.assertIn("<main>\n<h2>Archives</h2>", listing)
        for document in (home, archive, latest, listing):
            self.assertRegex(document, r'href="https://github.com/djalilchafai/watch-sites/tree/main/amw">Source code on GitHub</a>'
                                       r' · Generated on \d+ \w{3} \d{4} · \d\d:\d\d \w+( · Code [^<]*)?</p></footer>')
        for category in CATEGORIES:
            self.assertIn(category, archive)
        self.assertNotIn("example.Out", archive)
        self.assertIn('href="archives/" aria-label="All editions" title="All editions">▲</a>', home)
        self.assertNotIn('Permalink', home)
        self.assertIn('placeholder="Title, author or keyword…"', home)
        self.assertIn('<nav aria-label="Navigation">\n<h1><a href="../">arXiv Math Watch</a></h1>', archive)
        self.assertIn('href="./" aria-label="All editions"', archive)
        self.assertIn('href="2026-12-16.html" rel="next"', archive)
        self.assertIn('href="2026-12-15.html" rel="prev"', latest)
        self.assertIn('title="Next edition">▶</a>', archive)
        self.assertIn('title="Previous edition">◀</a>', latest)
        self.assertIn('href="archives/2026-12-15.html" rel="prev"', home)
        self.assertIn('title="Next edition unavailable">▶</span>', home)
        self.assertLess(listing.index("2026-12-16.html"), listing.index("2026-12-15.html"))
        self.assertIn('<h3 data-score="3"><span class="paper-title" tabindex="0" '
                      'aria-describedby="score-2612.00001">Sample topic &amp; test subject '
                      '&lt;script&gt;', archive)
        self.assertIn('<span class="paper-score" id="score-2612.00001" role="tooltip">3/5</span>', archive)
        self.assertIn('href="https://arxiv.org/pdf/2612.00001"', archive)
        self.assertIn('data-filename="de la Vallée Rivière - Sample topic &amp; test subject '
                      'script - arXiv_2612.00001.pdf"', archive)
        metadata = archive.split('<div class="paper-links">', 1)[1].split("</div>", 1)[0]
        self.assertIn('<span class="meta">example.A</span>', metadata)
        self.assertIn('href="https://arxiv.org/abs/2612.00001">arXiv</a>', metadata)
        self.assertIn('href="https://arxiv.org/html/2612.00001">HTML</a>', metadata)
        self.assertIn('href="https://arxiv.org/pdf/2612.00001"', metadata)
        self.assertIn('aria-controls="abstract-2612.00001" aria-expanded="false">Abstract', metadata)
        positions = [metadata.index(label) for label in (
            ">Abstract</button>", ">PDF</a>", ">HTML</a>", ">arXiv</a>", ">example.A</span>",
        )]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('<p class="abstract" id="abstract-2612.00001" hidden>A &lt; B</p>', archive)

    def test_sister_sites_are_linked_only_when_found_next_to_the_output(self):
        self.publish([entry(CATEGORIES[1], "2026-12-15")])
        self.assertNotIn('<div class="watch-sites"', (self.output / "index.html").read_text())
        (self.output.parent / "tcw").mkdir()
        (self.output.parent / "tcw/index.html").write_text("")
        import datetime as dt
        with patch("site_output.today", return_value=dt.date(2026, 12, 19)):  # Saturday
            self.publish([])  # nothing published, but the saved pages are updated
        for path, prefix in (("index.html", "../"), ("archives/index.html", "../../"),
                             ("archives/2026-12-15.html", "../../")):
            text = (self.output / path).read_text()
            self.assertEqual(text.count('<div class="watch-sites">'), 1)
            self.assertIn(f'<a href="{prefix}tcw/" aria-label="TCW" title="Tau Ceti Watch"><svg', text)
            self.assertIn('<span role="img" aria-current="page" aria-label="AMW" title="arXiv Math Watch"><svg', text)
            self.assertNotIn("aim/", text)
        (self.output.parent / "tcw/index.html").unlink()
        self.publish([entry(CATEGORIES[1], "2026-12-16")])
        for path in self.output.rglob("*.html"):
            self.assertNotIn('<div class="watch-sites"', path.read_text())

    def test_the_listing_holds_titles_and_authors_for_the_search_across_editions(self):
        self.publish([entry(CATEGORIES[1], "2026-12-15")])
        self.publish([entry(CATEGORIES[1], "2026-12-16", 6)])
        listing = (self.output / "archives/index.html").read_text()
        self.assertIn('<li data-search="Sample topic &amp; test subject &lt;script&gt; '
                      'Émile de la Vallée, Léa Rivière"><a href="2026-12-16.html">16 Dec 2026</a></li>', listing)
        self.assertIn('data-all="archives/"', (self.output / "index.html").read_text())
        self.assertIn('data-all="./"', (self.output / "archives/2026-12-15.html").read_text())
        self.assertNotIn("data-all", listing.split("<script>", 1)[0].split("<header>", 1)[1])

    def test_each_edition_has_one_line_above_its_papers(self):
        self.publish([entry(CATEGORIES[1], "2026-12-15")])
        path = self.output / "index.html"
        path.write_text(re.sub("<title>.*?</title>", "<title>AMW - 2026-12-15</title>", path.read_text()))
        site_output.refresh_pages(self.output)
        home = path.read_text()
        self.assertIn("<title>AMW – arXiv Math Watch – 15 Dec 2026</title>", home)
        papers = home.count("<article")
        self.assertEqual(home.count('<div class="section-header">'), 1)
        self.assertIn(f'<div class="section-header"><h2>{papers} paper', home)
        self.assertIn("data-panel-controls hidden", home)
        self.assertIn('<button type="button" data-download disabled', home.split('</header>')[0])
        self.assertEqual(home.count('<button type="button" data-download'), 1)

    def test_the_line_above_the_papers_counts_those_citing_the_author(self):
        page = ('<main>\n<article>a<strong class="meta" title="x">Cites Ana B (2)</strong></article>'
                '<article>b</article><article>c<strong class="meta" title="y">Cites Ana B (1)</strong></article>')
        self.assertRegex(site_output.section_header(page), "<h2>3 papers · <button [^>]*>2 with a citation</button> · scores are computed using your keywords</h2>")
        for mark in ('<strong class="meta" title="x">Citation</strong>', site_output.citation_mark("x")):
            self.assertRegex(site_output.section_header(f"<article>{mark}</article>"),
                             "<h2>1 paper · <button [^>]*>1 with a citation</button> · scores are computed using your keywords</h2>")
        self.assertIn("<h2>1 paper · scores are computed using your keywords</h2>", site_output.section_header("<article>a</article>"))

    def test_old_pages_follow_the_current_header_and_style(self):
        self.publish([entry(CATEGORIES[1], "2026-12-15")])
        path = self.output / "archives/2026-12-15.html"
        current = path.read_text()
        style = current[current.index("<style>"):current.index("</style>")]
        top = current[current.index("<header>"):current.index("</header>")]
        footer = current[current.index("<footer>"):current.index("</footer>") + len("</footer>\n")]
        stamp = re.search(r"Generated on ([^<]*)</p>", footer)[1]
        old_footer = "<footer><p>old</p><p>GitHub · Generated on 15 Dec 2026 · 08:00 CET</p></footer>\n"
        path.write_text(current.replace(footer, old_footer).replace(style, "<style>old").replace(
            top, '<header>\n<nav aria-label="Navigation">\n<h2 class="edition-heading">Edition for 2026-12-15</h2>\n</nav>\n'))
        import datetime as dt
        with patch("site_output.today", return_value=dt.date(2026, 12, 19)):  # Saturday
            self.publish([])
        # The page keeps its own generation time.
        self.assertEqual(path.read_text(), current.replace(stamp, "15 Dec 2026 · 08:00 CET"))

    def test_incomplete_or_stale_feed_preserves_latest_edition(self):
        self.publish([entry(CATEGORIES[1], "2026-12-16")])
        home = self.output / "index.html"
        previous = home.read_text()
        with self.assertRaisesRegex(RuntimeError, r"incomplete feeds: math \(feed truncated\)"):
            self.publish([entry(CATEGORIES[1], "2026-12-17")], ["math (feed truncated)"])
        self.assertFalse((self.output / "archives/2026-12-17.html").exists())
        # The page says why no new edition came, and nothing else changes.
        notice = re.search(r'<p class="notice" role="status">No new edition on .*?</p>\n', home.read_text())
        self.assertIn("in full: math (feed truncated). The edition was withheld", notice[0])
        self.assertEqual(home.read_text().replace(notice[0], ""), previous)
        self.publish([entry(CATEGORIES[1], "2026-12-15")])
        self.assertIn("still hold an older edition (2026-12-15)", home.read_text())
        self.assertEqual(home.read_text().count('class="notice"'), 1)
        # The next edition removes the notice.
        self.publish([entry(CATEGORIES[1], "2026-12-17")])
        self.assertNotIn('class="notice"', home.read_text())

    def test_only_the_archives_of_the_watched_categories_are_read(self):
        from types import SimpleNamespace
        rules = SimpleNamespace(categories={"math.PR", "cond-mat.stat-mech"}, bonus_categories={"math-ph"})
        self.assertEqual(amw.watched_archives(rules), ["cond-mat", "math", "math-ph"])

    def test_empty_feed_is_explained_on_the_latest_page(self):
        with patch("site_output.today", return_value=dt.date(2026, 12, 18)):  # Friday
            self.publish([])
        with patch("site_output.today", return_value=dt.date(2026, 12, 19)):  # Saturday
            self.publish([])
        self.assertFalse((self.output / "index.html").exists())
        self.publish([entry(CATEGORIES[1], "2026-12-18")])
        home = self.output / "index.html"
        with patch("site_output.today", return_value=dt.date(2026, 12, 19)):  # Saturday
            self.publish([])
        self.assertIn("no announcements on Saturdays and Sundays", home.read_text())
        with patch("site_output.today", return_value=dt.date(2026, 12, 22)):  # Tuesday
            self.publish([])
        self.assertIn("will then be added by the next update", home.read_text())
        self.assertEqual(home.read_text().count('class="notice"'), 1)

    def test_missed_edition_is_published_by_the_next_run(self):
        with patch("site_output.today", return_value=dt.date(2026, 12, 21)):  # Monday
            self.publish([entry(CATEGORIES[0], "2026-12-21")])
        asked = []

        def missed(days):
            asked.append(days)
            return {"2026-12-22": [entry(CATEGORIES[1], "2026-12-21", 2)]}  # nothing on the 23rd

        with patch("site_output.today", return_value=dt.date(2026, 12, 24)):  # Thursday
            self.publish([entry(CATEGORIES[2], "2026-12-24", 3)], missed=missed)
        self.assertEqual(asked, [["2026-12-22", "2026-12-23"]])
        self.assertEqual(site_output.saved_days(self.output), ["2026-12-24", "2026-12-22", "2026-12-21"])
        caught_up = (self.output / "archives/2026-12-22.html").read_text()
        self.assertIn("2612.00002", caught_up)
        self.assertIn('href="2026-12-24.html" rel="next"', caught_up)
        self.assertIn('href="2026-12-21.html" rel="prev"', caught_up)
        self.assertIn("<title>AMW – arXiv Math Watch – 24 Dec 2026</title>", (self.output / "index.html").read_text())

    def test_edition_missed_on_friday_is_the_latest_page_on_saturday(self):
        with patch("site_output.today", return_value=dt.date(2026, 12, 17)):
            self.publish([entry(CATEGORIES[0], "2026-12-17")])
        with patch("site_output.today", return_value=dt.date(2026, 12, 19)):
            self.publish([], missed=lambda days: {day: [entry(CATEGORIES[1], day, 2)] for day in days})
        home = (self.output / "index.html").read_text()
        self.assertIn("<title>AMW – arXiv Math Watch – 18 Dec 2026</title>", home)
        self.assertIn("no announcements on Saturdays and Sundays", home)

    def test_nothing_is_asked_when_no_edition_is_missing(self):
        def missed(days):
            self.fail(f"asked for {days}")

        for day in (17, 18, 21):  # Thursday, Friday, Monday
            with patch("site_output.today", return_value=dt.date(2026, 12, day)):
                self.publish([entry(CATEGORIES[0], f"2026-12-{day}")], missed=missed)

    def test_failed_catch_up_is_reported_after_the_current_edition(self):
        def missed(days):
            raise RuntimeError("arXiv unreachable")

        with patch("site_output.today", return_value=dt.date(2026, 12, 21)):
            self.publish([entry(CATEGORIES[0], "2026-12-21")])
        with patch("site_output.today", return_value=dt.date(2026, 12, 23)):
            with self.assertRaisesRegex(RuntimeError, r"missed editions \(2026-12-22\).*unreachable"):
                self.publish([entry(CATEGORIES[1], "2026-12-23")], missed=missed)
        self.assertIn("<title>AMW – arXiv Math Watch – 23 Dec 2026</title>", (self.output / "index.html").read_text())

    def test_mathjax_in_published_paper_titles_and_abstracts(self):
        atom = amw.NS["a"]
        article = entry(CATEGORIES[0], "2026-12-16")
        article.find(f"{{{atom}}}title").text = r"Sample topic and test subject for $\alpha < \beta$"
        article.find(f"{{{atom}}}summary").text = r"An identity \[x^2 + y^2 = z^2\] and \(x > 0\)."
        self.publish([article])

        for path in ("index.html", "archives/2026-12-16.html"):
            with self.subTest(path=path):
                document = (self.output / path).read_text()
                self.assertIn(r"$\alpha &lt; \beta$", document)
                self.assertIn(r'hidden>An identity \[x^2 + y^2 = z^2\] and \(x &gt; 0\).', document)
                self.assertIn('elements: [".paper-title", ".abstract"]', document)
                self.assertIn('[["$", "$"]]', document)
                self.assertIn("mathjax@4.1.3/tex-chtml.js", document)
        listing = (self.output / "archives/index.html").read_text()
        self.assertNotIn("tex-chtml.js", listing)

    def test_latex_accents_preserve_math_commands(self):
        source = r'Micha\l{} Zwierzy\'nski, G\"{o}del, Fran{\c{c}}ois, \v S, \'{\i}; $\alpha+\nabla$'
        expected = r'Michał Zwierzyński, Gödel, François, Š, í; $\alpha+\nabla$'
        self.assertEqual(amw.clean(source), expected)

    def test_only_high_scores_are_bold(self):
        paper, = self.select([entry(CATEGORIES[0], "2026-12-16")])
        for score in range(6):
            with self.subTest(score=score):
                rendered = paper_html({**paper, "score": score})
                value = f"{score}/5"
                if score >= 4:
                    value = f"<strong>{value}</strong>"
                self.assertIn(f'<h3 data-score="{score}">', rendered)
                self.assertIn(f'role="tooltip">{value}</span>', rendered)


if __name__ == "__main__":
    unittest.main()
