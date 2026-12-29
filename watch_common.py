"""What AIM, AMW and TCW share: sister-site links, the embedded icon, English dates,
the source link and safe page writes. Standard library only."""

import base64
from datetime import date, datetime
import functools
import html
import os
import re
from pathlib import Path
import subprocess
import sys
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


def page_title(site, detail=""):
    """The browser tab title, alike on the three sites and escaped: AIM – AI & Maths Watch – 28 Dec 2026.
    The acronym comes first, so that it stays visible in a narrow tab."""
    acronym, name = next((acronym, name) for key, acronym, name in WATCH_SITES if key == site)
    return html.escape(" – ".join(filter(None, (acronym, name, detail))), quote=False)


@functools.cache
def code_version():
    """The code at work, as its last commit: bb45fd3, 18 Dec 2026; "modified" is added when files
    differ from that commit. Empty outside a git clone."""
    def git(*command):
        return subprocess.run(["git", "-C", str(ROOT), *command], capture_output=True, text=True,
                              check=True, timeout=10).stdout.strip()
    try:
        commit, day = git("log", "-1", "--format=%h %cs").split()
        modified = git("status", "--porcelain", "--untracked-files=no")
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    return f"{commit}, {english_date(day)}" + (", modified" if modified else "")


def code_stamp(version):
    """What follows the generation time of a page, plain text: each saved edition keeps its own."""
    return f" · Code {html.escape(version)}" if version else ""


def generated_now():
    """The generation time of a page and its code: 18 Dec 2026 · 08:00 CET · Code bb45fd3, 18 Dec 2026."""
    now = datetime.now().astimezone()
    return f"{english_date(now)} · {now:%H:%M %Z}{code_stamp(code_version())}"


def source_link(site):
    return f'<a href="{SOURCE}/tree/main/{site}">Source code on GitHub</a>'


# The logos of the sister sites are dimmed until hovered; then their M and W turn upside down
# and back: AIM gets its W.
LOGO_STYLE = """<style>
.watch-sites>:not(style){display:flex;align-items:center;height:28px}
.brand-icon{height:19px;flex:none}
.watch-sites a:not(:hover,:focus-visible)>.brand-icon{opacity:.6}
.brand-icon .turn{transform-box:fill-box;transform-origin:center}
@media(prefers-reduced-motion:no-preference){a:hover>.brand-icon .turn,a:focus-visible>.brand-icon .turn{animation:turn 3.6s ease-in-out infinite}}
@keyframes turn{0%{transform:none}17%,50%{transform:rotate(180deg)}67%,100%{transform:rotate(360deg)}}
</style>"""


# The three sites: the mouse resting on a closed entry shows its abstract in a sheet laid over the
# page, under the entry, so that nothing moves; a click still opens the entry itself. The mouse
# goes through the sheet, and a touch screen, which has no hovering, never shows it.
PREVIEW_SCRIPT = """(() => {
  const sheet = document.createElement('div');
  sheet.setAttribute('aria-hidden', 'true');  // screen readers have the entry itself
  sheet.style.cssText = 'position:fixed;z-index:5;box-sizing:border-box;overflow:hidden;pointer-events:none;' +
    'padding:12px 42px;border:1px solid #b3c2b9;border-radius:6px;background:#fffdf8;' +
    'box-shadow:0 8px 24px #29554b33;font-size:15px;line-height:1.7;overflow-wrap:anywhere';
  let current = null, timer = 0;
  const hide = () => { clearTimeout(timer); sheet.remove(); };
  // A roadmap of TCW: a line per sentence. A period after a capital (an initial) or an abbreviation ends none.
  const sentence = /(?<=[^A-Z\\s.][.!?]\\)?)(?<!\\b(?:cf|vs|resp|al|Thm|Prop|Eq|Sec|Fig)\\.)\\s+(?=\\p{Lu}|$)/u;
  const lines = node => {
    if (node.nodeType !== Node.TEXT_NODE) return [node];
    const parts = node.data.split(sentence);
    if (!parts.at(-1) && node.nextSibling?.nodeName !== 'CODE') parts.splice(-2, 2, parts.at(-2) + ' ');
    return parts.flatMap((part, n) => n ? [document.createElement('br'), part] : [part]);
  };
  // A category of TCW: the latest of each of its lists.
  const latest = group => [...group.querySelectorAll(':scope > h3, :scope > ul')].map(part => {
    const copy = part.cloneNode(true), rest = [...copy.children].slice(4);
    if (part.nodeName === 'UL' && rest.length > 1) {
      rest.forEach(item => item.remove());
      copy.insertAdjacentHTML('beforeend', `<li><span></span><span class="muted">… and ${rest.length} more</span></li>`);
    }
    return copy;
  });
  const content = entry => {
    if (entry.matches('.recent-group')) return latest(entry);
    const abstract = entry.querySelector('.abstract, .story-abstract, .rm-details > p');
    if (!abstract) return [];
    const nodes = [...abstract.cloneNode(true).childNodes];
    return entry.matches('.roadmap-row') ? nodes.flatMap(lines) : nodes;
  };
  const show = entry => {
    const nodes = content(entry);
    if (!nodes.length || entry.open || entry.querySelector('[aria-expanded="true"], .rm-details[open]')) return;
    sheet.className = entry.matches('.recent-group') ? 'recent-group' : '';  // for the style of its lists
    sheet.replaceChildren(...nodes);
    const box = entry.getBoundingClientRect(), below = innerHeight - box.bottom, above = box.top;
    sheet.style.left = box.left + 'px';
    sheet.style.width = box.width + 'px';
    sheet.style.paddingLeft = entry.querySelector('h3, .notice-title, .recent-group > summary').getBoundingClientRect().left - box.left + 'px';
    sheet.style.maxHeight = Math.max(below, above) - 8 + 'px';
    document.body.append(sheet);
    const under = sheet.offsetHeight + 8 <= below || below >= above;
    sheet.style.top = (under ? box.bottom + 2 : box.top - 2 - sheet.offsetHeight) + 'px';
  };
  document.addEventListener('pointerover', event => {
    const entry = event.pointerType === 'mouse' && !event.target.closest('input') ? event.target.closest('main > article, details.notice, article.roadmap-row, details.recent-group') : null;
    if (entry === current) return;
    current = entry;
    hide();
    if (entry) timer = setTimeout(show, 400, entry);
  });
  document.documentElement.addEventListener('pointerleave', () => { current = null; hide(); });
  for (const type of ['click', 'keydown', 'scroll']) document.addEventListener(type, hide, {capture: true, passive: true});
})();"""


def icon(site):
    """The site's favicon.png as a data URI, embedded in each page so that archives need no extra file;
    with the <link> of the page head."""
    path = ROOT / site / "favicon.png"
    if not path.is_file():
        return "", ""
    uri = "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    return uri, f'<link rel="icon" type="image/png" href="{uri}">'


def logo(site):
    """logo.svg, the picture of a site in the links between sister sites."""
    return (ROOT / site / "logo.svg").read_text(encoding="utf-8").replace("\n", "")


def refresh_head(page, site, detail):
    """A saved page with the current tab title and icon."""
    page = re.sub(r"<title>.*?</title>", lambda _: f"<title>{page_title(site, detail)}</title>", page, count=1)
    return re.sub(r'<link rel="icon"[^>]*>', lambda _: icon(site)[1], page, count=1)


GITHUB_API = "https://api.github.com/"


def github_token():
    """An optional GitHub token: GITHUB_TOKEN, else ~/.config/watch-sites/github-token (owner-only).

    Everything works without one. Public reads need no permission; with a token, GitHub allows
    5,000 requests an hour instead of 60 for the whole machine."""
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        return token
    config = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    path = (config if config.is_absolute() else Path.home() / ".config") / "watch-sites" / "github-token"
    try:
        if path.stat().st_mode & 0o077:
            print(f"warning: {path} is readable by others (chmod 600); ignored", file=sys.stderr)
            return ""
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def github_authorize(request):
    """Add the optional token to a request for the GitHub API, and only there: the header is not
    passed on to a redirect."""
    token = github_token()
    if token and request.full_url.startswith(GITHUB_API):
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    return request


def watch_sites(output_dir, current, prefix):
    """The logos of this site and of the sister sites found next to output_dir, with links; prefix leads from a page to its parent."""
    found = {name for name, _, _ in WATCH_SITES
             if name != current and (Path(output_dir).parent / name / "index.html").is_file()}
    if not found:
        return ""
    links = [(f'<span role="img" aria-current="page" aria-label="{label}" title="{html.escape(title)}">{logo(name)}</span>'
              if name == current
              else f'<a href="{prefix}{name}/" aria-label="{label}" title="{html.escape(title)}">{logo(name)}</a>')
             for name, label, title in WATCH_SITES if name == current or name in found]
    return '<div class="watch-sites">' + LOGO_STYLE + "".join(links) + "</div>"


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
