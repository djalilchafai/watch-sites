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
    return token != "Y" and token.casefold() in PARTICLES  # "Jane Y Zhang": an initial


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
    s = re.sub(r"\\(math(bb|cal|rm|bf|frak|sf|scr)|text|operatorname|rm|bf|it|em)(?![a-zA-Z])\s*", "", s)
    s = unicodedata.normalize("NFC", normalize_space(s))

    # Remove the rest of the TeX and the characters forbidden by Windows; NUL and
    # other invisible characters go too, letters of every alphabet are preserved.
    s = re.sub(r'[\\/:*?"<>|${}^_]', "", s)
    s = "".join(ch for ch in s if not unicodedata.category(ch).startswith("C"))
    return normalize_space(s).strip(" .")


def author_stem(authors: list[str]) -> str:
    names = [family_name(a) for a in authors if normalize_space(a)]
    return " ".join(n for n in names if n)


def size(s: str) -> int:
    return len(s.encode())


def pdf_filename(authors, title, arxiv_id):
    """Same rules as the browser extension Click & Save: see tests/noms-communs.json.

    A file name holds 255 bytes: at most 120 for the authors, 240 in all; the title is what gets cut.
    """
    stem = sanitize_filename(author_stem(authors)) or "Anonymous"
    while size(stem) > 120:
        stem = stem.rpartition(" ")[0] or stem[:-1]
    end = f" - arXiv_{sanitize_filename(arxiv_id.replace('/', '.'))}.pdf"
    title = sanitize_filename(title) or "Untitled"
    while size(f"{stem} - {title}{end}") > 240:
        title = title[:-1]
    return f"{stem} - {title.strip()}{end}"
