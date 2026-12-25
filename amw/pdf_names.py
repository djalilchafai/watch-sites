"""PDF filename convention: Family names - Title - arXiv_ID.pdf."""

import re
import unicodedata

SUFFIXES = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv", "v"}


PARTICLES = {
    "ben", "bin", "ibn", "bou", "abu", "al", "el",
    "de", "del", "della", "der", "des", "di", "da", "dos", "das", "do", "du",
    "la", "le", "lo", "van", "von", "ten", "ter", "zu", "st", "st.", "saint", "y",
}


def is_particle(token: str) -> bool:
    return token.casefold() in PARTICLES


def normalize_space(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def family_name(author: str) -> str:
    author = normalize_space(author).strip(" ,;")
    if not author:
        return ""

    if "," in author:
        # arXiv sometimes exposes authors as "Family, Given Middle".
        # It may also misplace particles, e.g. "Arous, G. Ben" for
        # "G. Ben Arous": move trailing particles of the given part back.
        family, given = (normalize_space(x) for x in author.split(",", 1))
        given_parts = given.split()
        moved: list[str] = []
        while len(given_parts) > 1 and is_particle(given_parts[-1]):
            moved.insert(0, given_parts.pop())
        return " ".join(moved + [family]).strip(" ,;")

    parts = author.split()
    if not parts:
        return ""

    while len(parts) > 1 and parts[-1].casefold().strip(".") in SUFFIXES:
        parts.pop()

    if len(parts) == 1:
        return parts[0].strip(" ,;")

    # In normal "Given Middle Family" form, the family name is the last token,
    # preceded by any particles ("Ben Arous", "van der Vaart", "de la Salle").
    i = len(parts) - 1
    while i > 1 and is_particle(parts[i - 1]):
        i -= 1
    return " ".join(parts[i:]).strip(" ,;")


def sanitize_filename(s: str) -> str:
    # Keep Unicode letters (including accented characters) and normalize their
    # representation so that visually identical names use the same filename.
    s = unicodedata.normalize("NFC", normalize_space(s))

    # Remove characters forbidden by Windows; this is also safe on Unix-like
    # systems.  NUL and other invisible control/format characters are removed
    # separately, while letters from every Unicode alphabet are preserved.
    s = re.sub(r'[\\/:*?"<>|]', "", s)
    s = "".join(ch for ch in s if not unicodedata.category(ch).startswith("C"))
    s = normalize_space(s).strip(" .")
    return s[:220] or "untitled"


def author_stem(authors: list[str]) -> str:
    names = [family_name(a) for a in authors if normalize_space(a)]
    names = [n for n in names if n]
    return " ".join(names) or "Unknown"


def pdf_filename(authors, title, arxiv_id):
    stem = sanitize_filename(author_stem(authors))
    return f"{stem} - {sanitize_filename(title)} - arXiv_{sanitize_filename(arxiv_id)}.pdf"
