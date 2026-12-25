"""What AIM, AMW and TCW share: sister-site links, the embedded icon, English dates,
the source link and safe page writes. Standard library only."""

import base64
from datetime import date, datetime
import html
import os
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCE = "https://github.com/djalilchafai/watch-sites"
# Sister watch sites, linked from the header when they are published next to
# each other (same parent directory); nothing is shown when none is found.
WATCH_SITES = (("aim", "AIM", "AI & Maths Watch"), ("amw", "AMW", "arXiv Math Watch"),
               ("tcw", "TCW", "Tau Ceti Watch"))
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def english_date(value):
    """18 Dec 2026, whatever the locale of the cron process; value is a date, a datetime or YYYY-MM-DD."""
    if isinstance(value, str):
        value = date.fromisoformat(value)
    return f"{value.day} {MONTHS[value.month - 1]} {value.year}"


def generated_now():
    """The generation time of a page: 18 Dec 2026 · 08:00 CET."""
    now = datetime.now().astimezone()
    return f"{english_date(now)} · {now:%H:%M %Z}"


def source_link(site):
    return f'<a href="{SOURCE}/tree/main/{site}">Source code on GitHub</a>'


def icon(site):
    """The site's favicon.png as a data URI, embedded in each page so that archives need no extra file;
    with the <link> of the page head and the picture before the name of the site."""
    path = ROOT / site / "favicon.png"
    if not path.is_file():
        return "", "", ""
    uri = "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    return (uri, f'<link rel="icon" type="image/png" href="{uri}">',
            f'<img class="brand-icon" src="{uri}" alt="" width="24" height="24">')


def watch_sites(output_dir, current, prefix):
    """Links to the sister sites found next to output_dir; prefix leads from a page to its parent."""
    found = {name for name, _, _ in WATCH_SITES
             if name != current and (Path(output_dir).parent / name / "index.html").is_file()}
    if not found:
        return ""
    links = [(f'<span aria-current="page" title="{html.escape(title)}">{label}</span>' if name == current
              else f'<a href="{prefix}{name}/" title="{html.escape(title)}">{label}</a>')
             for name, label, title in WATCH_SITES if name == current or name in found]
    return '<div class="watch-sites">' + "".join(links) + "</div>"


def atomic_write(path, content, mode=0o600):
    """Replace a file atomically, on the same filesystem; owner-only unless mode says otherwise.

    An unchanged file is left alone and keeps its date, so that nothing is synchronized again;
    returns whether the file was written."""
    path = Path(path)
    if path.is_file() and not path.is_symlink() and path.read_bytes() == content.encode("utf-8"):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return True
