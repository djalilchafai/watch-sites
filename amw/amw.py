#!/usr/bin/env python3
import argparse
import datetime as dt
import email.utils
import html
from functools import partial
import json
import os
from pathlib import Path
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from keywords import weighted_keywords

# Limit arXiv requests to one every three seconds, including retries.
REQUEST_TIMEOUT = 60
MAX_ATTEMPTS = 5
MIN_RETRY_DELAY = 3.2
# Stop attempting requests once the collection deadline has passed.
TOTAL_TIMEOUT = 15 * 60
DEADLINE = time.monotonic() + TOTAL_TIMEOUT

# Set an optional contact address in the environment.
#   export ARXIV_CONTACT_EMAIL='first.last@example.org'
CONTACT_EMAIL = os.environ.get("ARXIV_CONTACT_EMAIL", "").strip()
USER_AGENT = "arXiv-Math-Watch/1.0"
if CONTACT_EMAIL:
    USER_AGENT += f" (mailto:{CONTACT_EMAIL})"

# Only the archives of the watched categories are read (math.PR -> math, cond-mat.stat-mech
# -> cond-mat): AMW watches mathematics, and a large feed such as cs (capped by arXiv
# at 2,000 entries) would block the edition. Followed authors are found in these archives.
FEED_CAP = 2000


def normalize(s):
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.lower().replace("-", " ")).strip()


def author_pattern(name):
    """Return the pattern of an author in a normalized, comma-separated list.

    The first word is the given name, the rest is the family name; middle
    initials are ignored. A single word is a family name.
    """
    first, *rest = name.split()
    last = normalize(" ".join(word for word in rest if not re.fullmatch(r"\w\.?", word)))
    if not last:
        return re.compile(rf"\b{re.escape(normalize(first))}\b")
    # Each part of the given name in full or abbreviated: "Max", "M." and "M"
    # for Max, but not "Mohamad"; "Jean-Luc", "J.-L.", "J.L." and "J." for
    # Jean-Luc. The given name starts the author's name: "Marc A. Modelis" is
    # not "A. Modelis".
    parts = []
    for part in normalize(first).replace(".", " ").split():
        given = ""
        for letter in reversed(part):
            given = f"{re.escape(letter)}(?:{given})?" if given else re.escape(letter)
        parts.append(rf"{given}\.?")
    given = parts[0] + "".join(rf"(?: ?{part})?" for part in parts[1:])
    return re.compile(rf"(?:^|, ){given}(?: [\w.]+)* {re.escape(last)}\b")


def keyword_pattern(k):
    k = normalize(k)
    if k.endswith("*"):
        return re.compile(rf"\b{re.escape(k[:-1])}")
    return re.compile(rf"\b{re.escape(k)}(?:e?s)?\b")


class Selection:
    def __init__(self, path):
        with path.open(encoding="utf-8") as file:
            data = json.load(file)
        if not isinstance(data, dict):
            raise ValueError("the configuration must be a JSON object")
        self.output_dir = data.get("output_dir")

        def values(key):
            items = data.get(key)
            if not isinstance(items, list) or not all(
                isinstance(item, str) and item.strip() for item in items
            ):
                raise ValueError(f"{key} must be a list of non-empty strings")
            return [item.strip() for item in items]

        self.categories = set(values("categories"))
        self.bonus_categories = set(values("bonus_categories"))
        # What this run could not do: the edition is published without it, and
        # the command then fails.
        self.problems = []

        # The user's own arXiv author identifier gives the papers whose
        # citations are marked.
        self.me, self.my_papers = None, []
        author_id = data.get("my_author_id")
        automatic = author_id is not None and not {"high_keywords", "medium_keywords"} & data.keys()
        if author_id is not None:
            try:
                self.me, entries = author_feed(author_id)
            except (RuntimeError, OSError, ValueError) as error:
                if automatic:
                    raise
                self.problem(f"citations not checked ({error})")
                entries = []
            titles = [clean(entry.findtext("a:title", default="", namespaces=NS))
                      for entry in entries]
            self.my_papers = [(paper_id(entry), title, title_words(title))
                              for entry, title in zip(entries, titles)]
        # Automatic mode: the first run also draws the keyword lists from these
        # papers and writes them to the settings.
        if automatic:
            texts = [
                normalize(title + " . "
                          + clean(entry.findtext("a:summary", default="", namespaces=NS)))
                for entry, title in zip(entries, titles)
            ]
            data["high_keywords"], data["medium_keywords"] = (
                [word for word, _ in level]
                for level in weighted_keywords(texts, recent_texts(self.categories))
            )
            write_settings(path, data)
            print(f"Wrote {len(data['high_keywords'])} high and {len(data['medium_keywords'])} "
                  f"medium keywords, drawn from the {len(texts)} papers of {author_id}, to {path}.",
                  file=sys.stderr)

        # Followed authors: a name pattern and the arXiv identifiers of known papers.
        self.authors = [(name, author_pattern(name), frozenset()) for name in values("authors")]
        # An arXiv author identifier gives the name and the papers that arXiv
        # links to the author's account, under any spelling of the name.
        for author_id in values("author_ids") if "author_ids" in data else []:
            try:
                name, entries = author_feed(author_id)
            except (RuntimeError, OSError, ValueError) as error:
                self.problem(f"followed author {author_id} skipped ({error})")
                continue
            self.authors.append((name, author_pattern(name), frozenset(map(paper_id, entries))))
        self.high = [(word, keyword_pattern(word)) for word in values("high_keywords")]
        self.medium = [(word, keyword_pattern(word)) for word in values("medium_keywords")]

    def problem(self, message):
        print(f"Warning: {message}.", file=sys.stderr)
        self.problems.append(message)

    def followed_authors(self, authors, arxiv_id):
        text = normalize(authors)
        return [name for name, pattern, papers in self.authors
                if arxiv_id in papers or pattern.search(text)]


def write_settings(path, data):
    """Replace the settings file, keeping its permissions."""
    temporary = path.with_name(f".{path.name}.new")
    try:
        with temporary.open("w", encoding="utf-8") as file:
            temporary.chmod(path.stat().st_mode & 0o777)
            json.dump(data, file, indent=2, ensure_ascii=False)
            file.write("\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def feed_url(archive):
    # The daily Atom feed supplies the entries for each announced edition.
    return "https://rss.arxiv.org/atom/" + archive


# Include new submissions and cross-listings. Skip replacement versions.
ANNOUNCE_TYPES = {"new", "cross"}

TEX_ACCENTS = {
    "\x60": "\u0300", "'": "\u0301", "^": "\u0302", "~": "\u0303",
    "=": "\u0304", "u": "\u0306", ".": "\u0307", '"': "\u0308",
    "r": "\u030a", "H": "\u030b", "v": "\u030c", "d": "\u0323",
    "c": "\u0327", "k": "\u0328", "b": "\u0331",
}
TEX_LETTERS = {
    "aa": "å", "AA": "Å", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ",
    "o": "ø", "O": "Ø", "l": "ł", "L": "Ł", "ss": "ß",
}
TEX_BASE = r"(?:[A-Za-z]|\\[ij](?![A-Za-z])(?:\{\})?)"
TEX_ACCENT = re.compile(
    r"(?P<group>\{)?\\(?P<accent>[\x60'^~=.\"]|[uvrHdckb](?=[\s{\\]))\s*"
    rf"(?P<base>\{{\s*{TEX_BASE}\s*\}}|{TEX_BASE})(?(group)\}})"
)
TEX_LETTER = re.compile(
    rf"(?P<group>\{{)?\\(?P<letter>{'|'.join(TEX_LETTERS)})(?![A-Za-z])(?:\{{\}})?(?(group)\}})"
)


def clean(s):
    def accented(match):
        base = match["base"].strip("{} \t\r\n")
        if base.startswith("\\"):
            base = base[1]
        return unicodedata.normalize("NFC", base + TEX_ACCENTS[match["accent"]])

    text = TEX_ACCENT.sub(accented, s or "")
    text = TEX_LETTER.sub(lambda match: TEX_LETTERS[match["letter"]], text)
    return re.sub(r"\s+", " ", text).strip()


def score_paper(title, summary, categories, rules):
    # Normalize case, accents, and hyphens so equivalent terms match.
    text = normalize(f"{title} {summary} {' '.join(categories)}")

    high_hits = [k.rstrip("*") for k, pat in rules.high if pat.search(text)]
    medium_hits = [k for k, pat in rules.medium if pat.search(text)]

    score = 0
    if high_hits:
        score += min(4, len(high_hits) + 1)
    if medium_hits:
        score += min(2, len(medium_hits))

    # Award a bonus point for preferred categories.
    if rules.bonus_categories.intersection(categories):
        score += 1

    score = min(score, 5)
    return score, high_hits[:5], medium_hits[:5]


def retry_delay(headers, attempt):
    """Calculate how long to wait before retrying.

    Retry-After may contain seconds or an HTTP date. Without a usable header,
    use exponential backoff with a small random delay.
    """
    value = headers.get("Retry-After") if headers is not None else None
    if value:
        value = value.strip()
        try:
            return max(MIN_RETRY_DELAY, float(value))
        except ValueError:
            try:
                retry_at = email.utils.parsedate_to_datetime(value)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=dt.timezone.utc)
                seconds = (retry_at - dt.datetime.now(dt.timezone.utc)).total_seconds()
                return max(MIN_RETRY_DELAY, seconds)
            except (TypeError, ValueError, OverflowError):
                pass

    # 15, 30, 60, or 120 seconds, plus a small random delay.
    return max(MIN_RETRY_DELAY, 15 * (2 ** attempt) + random.uniform(0, 2))


def fetch_arxiv(url):
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/atom+xml, application/xml;q=0.9",
    }
    if CONTACT_EMAIL:
        headers["From"] = CONTACT_EMAIL

    retryable_statuses = {429, 500, 502, 503, 504}
    last_error = None

    for attempt in range(MAX_ATTEMPTS):
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in retryable_statuses:
                raise
            if attempt == MAX_ATTEMPTS - 1:
                break

            delay = retry_delay(error.headers, attempt)
            if time.monotonic() + delay > DEADLINE:
                break
            print(
                f"arXiv returned HTTP {error.code}. Retrying in "
                f"{delay:.0f} s ({attempt + 2}/{MAX_ATTEMPTS}).",
                file=sys.stderr,
            )
            error.close()
            time.sleep(delay)
        except urllib.error.URLError as error:
            last_error = error
            if attempt == MAX_ATTEMPTS - 1:
                break

            delay = max(MIN_RETRY_DELAY, 5 * (2 ** attempt) + random.uniform(0, 1))
            if time.monotonic() + delay > DEADLINE:
                break
            print(
                f"Network error contacting arXiv ({error.reason}). "
                f"Retrying in {delay:.0f} s ({attempt + 2}/{MAX_ATTEMPTS}).",
                file=sys.stderr,
            )
            time.sleep(delay)

    if isinstance(last_error, urllib.error.HTTPError) and last_error.code == 429:
        raise RuntimeError(
            "arXiv is still rate-limiting this network address (HTTP 429). "
            "Check for other programs or cron jobs contacting arXiv from the same connection."
        ) from last_error

    raise RuntimeError(
        f"could not fetch the arXiv feed {url}: "
        f"{last_error}"
    ) from last_error


NS = {
    "a": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
    "dc": "http://purl.org/dc/elements/1.1/",
}


def author_feed(author_id):
    """Return the name of an arXiv author and the entries of the author's papers.

    The identifier is a public arXiv author identifier such as warner_s_1, or
    the ORCID iD linked to the arXiv account.
    """
    if not isinstance(author_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", author_id):
        raise ValueError(f"not an arXiv author identifier such as warner_s_1: {author_id!r}")
    try:
        feed = fetch_arxiv(f"https://arxiv.org/a/{author_id}.atom2")
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        raise ValueError(f"arXiv has no public author identifier {author_id}") from error
    try:
        root = ET.fromstring(feed)
    except ET.ParseError as error:
        raise RuntimeError(f"could not read the arXiv feed of author {author_id}: {error}") from error
    entries = root.findall("a:entry", NS)
    if not entries:
        raise ValueError(f"arXiv lists no paper for author {author_id}")
    # Space the next arXiv request.
    time.sleep(MIN_RETRY_DELAY)
    title = clean(root.findtext("a:title", default="", namespaces=NS))
    name = re.sub(r"'s? articles on arXiv$", "", title)
    return name, entries


# Recent papers read as background for the automatic keywords: the arXiv API
# gives at most this many per request.
BACKGROUND_PAPERS = 2000


def recent_texts(categories):
    """Return the normalized title and abstract of recent papers of some categories."""
    query = urllib.parse.quote(" OR ".join(f"cat:{category}" for category in sorted(categories)))
    feed = fetch_arxiv("https://export.arxiv.org/api/query?sortBy=submittedDate"
                       f"&sortOrder=descending&max_results={BACKGROUND_PAPERS}"
                       f"&search_query={query}")
    try:
        entries = ET.fromstring(feed).findall("a:entry", NS)
    except ET.ParseError as error:
        raise RuntimeError(f"could not read the recent papers from arXiv: {error}") from error
    if not entries:
        raise RuntimeError("arXiv gave no recent paper for the categories")
    # Space the next arXiv request.
    time.sleep(MIN_RETRY_DELAY)
    return [
        normalize(clean(entry.findtext("a:title", default="", namespaces=NS)) + " . "
                  + clean(entry.findtext("a:summary", default="", namespaces=NS)))
        for entry in entries
    ]


def paper_id(entry):
    """Return the arXiv identifier of a feed entry, without its version."""
    arxiv_id = entry.findtext("a:id", default="", namespaces=NS)
    arxiv_id = re.sub(r"^(?:oai:arXiv\.org:|https?://arxiv\.org/abs/)", "", arxiv_id)
    return re.sub(r"v\d+$", "", arxiv_id)


def plain_words(text):
    """Reduce a text to its normalized words, to compare titles."""
    return " ".join(re.findall(r"[^\W_]+", normalize(text)))


def title_words(title):
    """Return the words by which a title is recognized in a bibliography.

    They are those of its longest part without a formula. A part of fewer than
    four words is too short to recognize: the result is then empty.
    """
    words = plain_words(max(re.split(r"\$[^$]*\$", title), key=len))
    return words if len(words.split()) >= 4 else ""


def family_name(name):
    """The family name in "Given name Family name": every word but the first."""
    words = name.split()
    return " ".join(words[1:] or words)


def cited_titles(page, arxiv_id, my_papers, family_name):
    """Return the titles of the user's papers cited in the arXiv HTML of a paper.

    A paper is cited when its arXiv identifier is in the bibliography, or its
    title is in a reference that also names the user (family_name): a short
    title can be part of another title, such as "Around the circular law" in
    "Fluctuation around the circular law for random matrices with real entries".
    Without a bibliography section, search the whole page as one reference.
    """
    page = page[max(page.find("ltx_bibliography"), 0):]
    references = [f" {plain_words(html.unescape(re.sub(r'<[^>]+>', ' ', item)))} "
                  for item in re.split(r'<li[^>]*class="ltx_bibitem', page)]
    name = f" {plain_words(family_name)} "
    return [
        title for cited_id, title, words in my_papers
        if cited_id != arxiv_id and (
            words and any(f" {words} " in text and name in text for text in references)
            or re.search(rf"(?<![\w.]){re.escape(cited_id)}(?!\d)", page))
    ]


def mark_citations(papers, rules):
    """Record in each paper the user's papers that it cites.

    The citations of a paper stay unknown (None) when arXiv has no HTML
    version of it, which is normal, or when the page cannot be read, which is
    a problem of the run.
    """
    absent = failed = 0
    for paper in papers:
        paper["cited_author"] = rules.me
        paper["cites"] = None
        if time.monotonic() > DEADLINE:
            failed += 1
            continue
        time.sleep(MIN_RETRY_DELAY)
        try:
            page = fetch_arxiv(f"https://arxiv.org/html/{paper['id']}")
        except urllib.error.HTTPError as error:
            if error.code != 404:
                failed += 1
            else:
                absent += 1
            continue
        except (RuntimeError, OSError):
            failed += 1
            continue
        paper["cites"] = cited_titles(page.decode("utf-8", "replace"), paper["id"],
                                      rules.my_papers, family_name(rules.me))
    if absent:
        print(f"Citations not checked for {absent} of {len(papers)} papers "
              "(no HTML version on arXiv).", file=sys.stderr)
    if failed:
        rules.problem(f"citations not checked for {failed} of {len(papers)} papers "
                      "(arXiv pages not read)")


def watched_archives(rules):
    """The arXiv archives of the watched categories, each read as one feed."""
    return sorted({category.split(".")[0] for category in rules.categories | rules.bonus_categories})


def fetch_entries(archives):
    """Return unique entries from all archives, together with failed archives.

    A feed truncated at arXiv's limit is replaced by the listing of the same day, which
    is complete. Warn when an archive cannot be read; each failed archive comes with its
    reason, e.g. "cs (feed unreadable: timed out)".
    """
    entries, seen, failed = [], set(), []
    for i, archive in enumerate(archives):
        if time.monotonic() > DEADLINE:
            failed.append(f"{archive} (not read: time limit reached)")
            continue
        if i:
            time.sleep(MIN_RETRY_DELAY)
        try:
            root = ET.fromstring(fetch_arxiv(feed_url(archive)))
        except (RuntimeError, OSError, ET.ParseError) as e:  # OSError includes URLError and timeouts.
            print(f"Warning: skipped archive {archive} ({e}).", file=sys.stderr)
            failed.append(f"{archive} (feed unreadable: {e})")
            continue
        feed_entries = root.findall("a:entry", NS)
        if len(feed_entries) >= FEED_CAP:
            truncated = f"feed truncated at arXiv's limit of {FEED_CAP} entries"
            try:
                feed_entries = listed_entries(archive, feed_entries)
                print(f"{archive}: {truncated}; {len(feed_entries)} new papers read in arXiv's listing instead.")
            except (RuntimeError, OSError, ET.ParseError) as e:
                print(f"Warning: {archive}: {truncated}; listing not read ({e}).", file=sys.stderr)
                failed.append(f"{archive} ({truncated}, and listing not read)")
        for entry in feed_entries:
            eid = paper_id(entry)
            if eid not in seen:
                seen.add(eid)
                entries.append(entry)
    if len(failed) == len(archives) and not entries:
        raise RuntimeError("could not read any arXiv feed")
    return entries, failed


# Papers per page of an arXiv listing, and per request to the arXiv API.
LISTING_PAGE = 2000
API_PAPERS = 200
LISTING_MARK = re.compile(r'<h3>\w{3}, (?P<day>\d{1,2} \w{3} \d{4})|href\s*="/abs/(?P<id>[^"]+)" title="Abstract"')


def announced_papers(archive, days):
    """Return the identifiers announced in an archive on some days: {day: set of identifiers}.

    The listing of the past week gives, for the last five announcements, the new
    submissions and the cross-listings under the date of their edition.
    """
    announced = {}
    skip, day = 0, None
    while True:
        listing = fetch_arxiv(f"https://arxiv.org/list/{archive}/pastweek"
                              f"?skip={skip}&show={LISTING_PAGE}").decode("utf-8")
        time.sleep(MIN_RETRY_DELAY)
        total = re.search(r"Total of (\d+) entries", listing)
        if not total:
            raise RuntimeError(f"could not read the arXiv listing of {archive}")
        for mark in LISTING_MARK.finditer(listing):
            if mark["day"]:
                day = dt.datetime.strptime(mark["day"], "%d %b %Y").date().isoformat()
            elif day in days:
                announced.setdefault(day, set()).add(mark["id"])
        skip += LISTING_PAGE
        # The latest editions come first: stop once past the oldest wanted day.
        if skip >= int(total[1]) or (day and day < min(days)):
            return announced


def fetch_missed(archives, days):
    """Return the entries of past editions, from arXiv's listings and API: {day: entries}.

    The daily feeds carry the current edition only. A day without announcement
    (arXiv holiday) is absent from the result.
    """
    announced = {}
    for archive in archives:
        for day, ids in announced_papers(archive, days).items():
            announced.setdefault(day, set()).update(ids)
    editions = {}
    for day, ids in announced.items():
        ids = sorted(ids)
        editions[day] = []
        for start in range(0, len(ids), API_PAPERS):
            batch = ids[start:start + API_PAPERS]
            feed = fetch_arxiv("https://export.arxiv.org/api/query?"
                               f"max_results={len(batch)}&id_list={','.join(batch)}")
            time.sleep(MIN_RETRY_DELAY)
            entries = ET.fromstring(feed).findall("a:entry", NS)
            if len(entries) != len(batch):
                raise RuntimeError(f"arXiv gave {len(entries)} of {len(batch)} papers "
                                   f"of the {day} edition")
            for entry in entries:
                # The listings hold no replacement: every paper is new in its archive.
                ET.SubElement(entry, f"{{{NS['arxiv']}}}announce_type").text = "new"
            editions[day] += entries
    return editions


def listed_entries(archive, feed_entries):
    """Return the entries of the edition of a truncated feed, all of them, from arXiv's listing and API."""
    published = max(entry.findtext("a:published", default="", namespaces=NS) for entry in feed_entries)
    entries = fetch_missed([archive], [published[:10]]).get(published[:10])
    if not entries:
        raise RuntimeError(f"no {published[:10]} edition in the listing")
    for entry in entries:
        # As in the feeds, the date of the edition instead of that of the submission.
        entry.find("a:published", NS).text = published
    return entries


def select_papers(entries, rules):
    ns = NS
    selected = []

    for entry in entries:
        announce = entry.findtext("arxiv:announce_type", default="", namespaces=ns).strip()
        if announce not in ANNOUNCE_TYPES:
            continue

        title = clean(entry.findtext("a:title", default="", namespaces=ns))
        summary = clean(entry.findtext("a:summary", default="", namespaces=ns))
        summary = re.sub(r"^arXiv:\S+ Announce Type: \S+ Abstract: ", "", summary)
        arxiv_id = paper_id(entry)
        published_raw = entry.findtext("a:published", default="", namespaces=ns)
        updated_raw = entry.findtext("a:updated", default="", namespaces=ns)

        author_names = [clean(node.findtext("a:name", default="", namespaces=ns))
                        for node in entry.findall("a:author", ns)]
        if not any(author_names):
            creator = clean(entry.findtext("dc:creator", default="", namespaces=ns))
            author_names = [name for name in creator.split(", ") if name]
        categories = [c.attrib.get("term", "") for c in entry.findall("a:category", ns)]

        authors = ", ".join(author_names)
        followed = rules.followed_authors(authors, arxiv_id)
        if rules.categories.intersection(categories):
            score, high_hits, medium_hits = score_paper(title, summary, categories, rules)
        elif followed:
            score, high_hits, medium_hits = 0, [], []
        else:
            continue
        if score >= 3 or followed:
            selected.append({
                "followed": followed,
                "title": title,
                "authors": authors,
                "author_names": author_names,
                "id": arxiv_id,
                "published": published_raw[:10],
                "updated": updated_raw[:10],
                "categories": ", ".join(categories),
                "score": score,
                "high_hits": high_hits,
                "medium_hits": medium_hits,
                "summary": summary,
                "cites": [],
            })

    selected.sort(key=lambda paper: (bool(paper["followed"]), paper["score"]), reverse=True)
    if rules.my_papers:
        mark_citations(selected, rules)
    return selected


def print_digest(selected, failed, today):
    print(f"arXiv Math Watch — {today}\n")
    if failed:
        print(f"Warning: results are incomplete for these archives: {', '.join(failed)}\n")

    if not selected:
        print("No highly relevant papers today.")
        return

    for p in selected:
        why_terms = p["high_hits"] or p["medium_hits"]
        why = ", ".join(why_terms) if why_terms else "general topic match"
        if p["followed"]:
            why = f"followed author ({', '.join(p['followed'])}), {why}"

        print(f"## {p['score']}/5 {p['title']}")
        print(f"Authors: {p['authors']}")
        print(f"arXiv: https://arxiv.org/abs/{p['id']}")
        print(f"PDF: https://arxiv.org/pdf/{p['id']}")
        print(f"Categories: {p['categories']}")
        print(f"Published: {p['published']} | Updated: {p['updated']}")
        print(f"Why selected: {why}.")
        if p["cites"]:
            print(f"Cites {p['cited_author']}: {'; '.join(p['cites'])}")
        elif p["cites"] is None:
            print("Citations not checked.")
        print(f"Abstract: {p['summary'][:900]}{'…' if len(p['summary']) > 900 else ''}")
        print()


def main():
    parser = argparse.ArgumentParser(description="AMW — arXiv Math Watch")
    parser.add_argument("--config", type=Path, required=True, help="local JSON configuration file")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--output-dir", type=Path, help="override output_dir in the local settings")
    destination.add_argument("--stdout", action="store_true", help="print the digest instead of publishing")
    args = parser.parse_args()
    try:
        config = args.config.expanduser().resolve()
        rules = Selection(config)
        select = partial(select_papers, rules=rules)
        output = args.output_dir
        if not args.stdout and output is None and rules.output_dir is not None:
            if not isinstance(rules.output_dir, str) or not rules.output_dir.strip():
                raise ValueError("output_dir must be a non-empty path")
            configured = Path(rules.output_dir).expanduser()
            output = config.parent / configured
        if output is None:
            entries, failed = fetch_entries(watched_archives(rules))
            print_digest(select(entries), failed, dt.date.today().isoformat())
        else:
            from site_output import publish

            output = output.expanduser().resolve()
            if output == config or output in config.parents:
                raise ValueError("the public output must not contain the settings file")
            archives = watched_archives(rules)
            publish(output, partial(fetch_entries, archives), select, partial(fetch_missed, archives))
        if rules.problems:
            raise RuntimeError("incomplete run: " + "; ".join(rules.problems))
    except (RuntimeError, OSError, ValueError) as error:
        parser.exit(1, f"AMW error: {error}\n")


if __name__ == "__main__":
    main()
