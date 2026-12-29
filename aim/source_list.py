"""The sources to read: the first list, their addresses, and the commands that manage them."""
import hashlib
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import private_files

SOURCES = [
    "Levent Alpöge — X : @__alpoge__",
    "Scott Armstrong — X : @scottnarmstrong",
    "Timothy Gowers — X : @wtgowers",
    "Sébastien Bubeck — X : @SebastienBubeck",
    "Thomas Bloom — X : @thomasfbloom",
    "Daniel Litt — X : @littmath",
    "Alex Kontorovich — X : @AlexKontorovich",
    "François Charton — X : @f_charton",
    "Leonardo de Moura — X : @Leonard41111588",
    "Boaz Barak — X : @boazbaraktcs",
    "Lean — X : @leanprover",
    "Project Numina — X : @ProjectNumina",
    "Harmonic — X : @HarmonicMath",
    "Axiom — X : @axiommathai",
    "Epoch AI — X : @EpochAIResearch",
    "OpenAI — X : @OpenAI",
    "Anthropic — X : @AnthropicAI",
    "Google DeepMind — X : @GoogleDeepMind",
    "Mistral AI — X : @MistralAI ; official website https://mistral.ai/",
    "Terence Tao — blog What's New https://terrytao.wordpress.com/",
    "Terence Tao — Mastodon https://mathstodon.xyz/@tao",
    "Terence Tao — Bluesky @teorth.bsky.social",
    "Timothy Gowers — Bluesky @wtgowers.bsky.social",
    "Daniel Litt — Bluesky @littmath.bsky.social",
    "Daniel Litt — Mastodon @littmath@mathstodon.xyz",
    "Lean — Bluesky @lean-lang.org",
    "Lean — Mastodon @leanprover@functional.cafe",
    "Epoch AI — Bluesky @epochai.bsky.social",
    "Kevin Buzzard — blog Xena https://xenaproject.wordpress.com/",
    "Simon Frieder — blog https://www.friederrrr.org/blog",
    # Benchmarks of AI for mathematics: leaderboards and results.
    "First Proof — research-level problems posed by mathematicians, and AI results https://1stproof.org/",
    "Epoch AI — FrontierMath benchmark and leaderboard https://epoch.ai/benchmarks/frontiermath",
    "MathArena — evaluations on new mathematics competitions https://matharena.ai/",
    "PutnamBench — formal theorem-proving leaderboard https://trishullab.github.io/PutnamBench/leaderboard.html",
    "Erdős Problems — status of the problems, including AI-assisted solutions https://www.erdosproblems.com/",
    "Quanta Magazine — https://www.quantamagazine.org/ ; follow Transformation, the weekly dispatch on mathematics and AI, and related research reporting",
    "Nature — mathematics news https://www.nature.com/subjects/mathematics ; focus on AI for mathematical research and developments in the mathematical community",
    "South China Morning Post — China science https://www.scmp.com/news/china/science ; focus on AI for mathematics, research alliances and institutional initiatives; verify announcements against primary sources",
    "The Chosun Daily — English industry news https://www.chosun.com/english/industry-en/ ; focus on AI for mathematical research and research institutions in Asia; trace repeated reporting to its original source",
]
# Source management is entirely local: parsing a URL is NOT identity verification,
# subscription, or an API connection. Existing free-form strings remain accepted.
SOURCE_KINDS = ('auto', 'x', 'website', 'rss', 'mastodon', 'bluesky', 'github', 'youtube')


def source_text(value, field, limit=4000, empty=False):
    if not isinstance(value, str) or len(value) > limit or re.search(r'[\x00-\x1f\x7f]', value):
        raise ValueError(field + ': invalid or too long text')
    value = value.strip()
    if not value and not empty:
        raise ValueError(field + ': empty text')
    return value


def normalize_source_address(value, kind='auto'):
    """Normalize a public URL or profile handle without fetching it."""
    value = source_text(value, 'Address', 3000)
    if kind not in SOURCE_KINDS:
        raise ValueError('Unknown source type: ' + str(kind))
    if re.fullmatch(r'@[A-Za-z0-9_]+@[A-Za-z0-9.-]+', value):
        user, host = value[1:].split('@')
        value = 'https://' + host.lower() + '/@' + user
        if kind == 'auto':
            kind = 'mastodon'
    elif value.startswith('@') and re.fullmatch(r'@[A-Za-z0-9_.-]+', value):
        handle = value[1:]
        if kind == 'bluesky' or (kind == 'auto' and '.' in handle):
            value = 'https://bsky.app/profile/' + handle
        elif kind in ('auto', 'x'):
            value = 'https://x.com/' + handle
        else:
            raise ValueError('Give a full URL for this source type')
    elif not value.startswith(('https://', 'http://')) and re.match(
            r'^(?:www\.)?(?:x\.com|twitter\.com|bsky\.app)/', value, re.I):
        value = 'https://' + value
    private_files.safe_url(value)
    parts = urlsplit(value)
    host = parts.hostname.lower().rstrip('.')
    path = parts.path
    detected = 'website'
    if host in ('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com',
                'mobile.twitter.com', 'mobile.x.com'):
        handle = path.strip('/')
        if (not re.fullmatch(r'[A-Za-z0-9_]{1,15}', handle)
                or handle.lower() in ('home', 'search', 'explore', 'i', 'intent', 'settings', 'messages')):
            raise ValueError('Twitter/X: give a profile (@account or https://x.com/account), not a post')
        value, detected = 'https://x.com/' + handle.lower(), 'x'
    elif host in ('bsky.app', 'www.bsky.app'):
        match = re.fullmatch(r'/profile/([A-Za-z0-9.:-]+)/?', path)
        if not match:
            raise ValueError('Bluesky: give a profile URL, not a post')
        value, detected = 'https://bsky.app/profile/' + match[1].lower(), 'bluesky'
    else:
        if host in ('github.com', 'www.github.com'):
            detected = 'github'
        elif host in ('youtube.com', 'www.youtube.com', 'm.youtube.com'):
            detected = 'youtube'
        elif re.fullmatch(r'/@[A-Za-z0-9_.-]+/?', path):
            detected = 'mastodon'
        elif re.search(r'(?:/feed/?$|/rss/?$|\.(?:rss|atom|xml)$)', path, re.I):
            detected = 'rss'
        # Do not discard meaningful query parameters in feeds/websites.
        query = urlencode([(k, val) for k, val in parse_qsl(parts.query, keep_blank_values=True)
                           if not k.lower().startswith('utm_') and k.lower() not in ('fbclid', 'gclid')])
        port = (':' + str(parts.port)) if parts.port is not None else ''
        authority = ('[' + host + ']' if ':' in host else host) + port
        value = urlunsplit((parts.scheme, authority, path or '/', query, ''))
    if kind in ('x', 'bluesky') and detected != kind:
        raise ValueError('The requested type does not match a profile of type ' + kind)
    kind = detected if kind == 'auto' else kind
    private_files.safe_url(value)
    return kind, value


def source_id(key):
    return 'src-' + hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]


def source_view(entry):
    """A uniform in-memory view; never rewrites legacy strings on read."""
    if isinstance(entry, str):
        query = source_text(entry, 'Source', 8000)
        match = re.search(r'\bX\s*:\s*(@[A-Za-z0-9_]+)', query)
        if match:
            kind, url = normalize_source_address(match[1])
            name = query.split('—')[0].strip()
            return {'id': source_id(url), 'kind': kind, 'url': url,
                    'name': name, 'notes': '', 'enabled': True, 'query': query}
        return {'id': source_id('legacy:' + query), 'kind': 'legacy', 'url': None,
                'name': query.split('—')[0].strip(), 'notes': '', 'enabled': True, 'query': query}
    if not isinstance(entry, dict):
        raise ValueError('sources.json: each source must be a string or an object')
    required = {'id', 'kind', 'url', 'name', 'notes', 'enabled'}
    if not required <= set(entry) or set(entry) - required - {'query'}:
        raise ValueError('Structured source: missing or unknown fields')
    result = dict(entry)
    for field, limit in (('name', 240), ('notes', 4000)):
        result[field] = source_text(result[field], field, limit, empty=field == 'notes')
    if type(result['enabled']) is not bool or not re.fullmatch(r'src-[a-f0-9]{12}', str(result['id'])):
        raise ValueError('Structured source: invalid ID or state')
    if result['kind'] == 'legacy':
        if result['url'] is not None or 'query' not in result:
            raise ValueError('Legacy source: search text missing')
        result['query'] = source_text(result['query'], 'query', 8000)
    else:
        kind, url = normalize_source_address(result['url'], result['kind'])
        result['kind'], result['url'] = kind, url
        if 'query' in result:
            result['query'] = source_text(result['query'], 'query', 8000)
    return result


def read_sources(root):
    entries = private_files.load(root / 'sources.json')
    if not isinstance(entries, list) or len(entries) > 500:
        raise ValueError('sources.json must contain a list of at most 500 sources')
    for entry in entries:
        source_view(entry)
    return entries


def source_prompt_entries(root):
    result = []
    for entry in read_sources(root):
        source = source_view(entry)
        if not source['enabled']:
            continue
        text = source.get('query') or (source['name'] + ' — ' + source['kind'] + ': ' + source['url'])
        if source['notes']:
            text += ' — Research focus: ' + source['notes']
        result.append(text)
    if not result:
        raise ValueError('No active source; add or re-enable at least one source')
    return result


# Lab: (official website, X account, GitHub organization).  Many lab websites
# need JavaScript, which Codex cannot run: the program reads them with Chromium
# (check_websites), and their GitHub organizations, read through the public API,
# carry the same releases (models, provers, papers, code).  No website (None) when
# it has no page of news: only a commercial home page.
# In this order, which is the priority of the GitHub organizations (github_orgs): mathematics first.
PRIORITY_RESEARCH_CHANNELS = {
    'Google DeepMind': ('https://deepmind.google/blog/', 'googledeepmind', 'google-deepmind'),
    'OpenAI': ('https://openai.com/research/', 'openai', 'openai'),
    'Anthropic': ('https://www.anthropic.com/research', 'anthropicai', 'anthropics'),
    'DeepSeek': ('https://www.deepseek.com/en/news/', 'deepseek_ai', 'deepseek-ai'),
    'ByteDance Seed': ('https://seed.bytedance.com/en/research', None, 'bytedance-seed'),
    'Shanghai AI Laboratory / InternLM': ('https://www.shlab.org.cn/research', None, 'internlm'),
    'Project Numina': ('https://projectnumina.ai/research.html', 'projectnumina', 'project-numina'),
    'Axiom': ('https://axiommath.ai/', 'axiommathai', 'axiommath'),
    'Harmonic': ('https://www.harmonic.fun/news', 'harmonicmath', 'harmonic-ai'),
    'Math, Inc.': ('https://www.math.inc/blog', None, 'math-inc'),
    'Alibaba Qwen': ('https://qwen.ai/research', None, 'qwenlm'),
    'Moonshot AI / Kimi': ('https://www.kimi.com/blog/', None, 'moonshotai'),
    'Mistral AI': ('https://mistral.ai/news/', 'mistralai', 'mistralai'),
    'Zhipu AI / Z.ai': ('https://docs.z.ai/release-notes/new-released', None, 'zai-org'),
    'MiniMax': ('https://www.minimax.io/blog', None, 'minimax-ai'),
    'Tencent Hunyuan / Hy': ('https://www.tencent.com/en-us/media.html', None, 'tencent-hunyuan'),
    'StepFun': (None, None, 'stepfun-ai'),
    'Xiaomi MiMo': ('https://mimo.mi.com/docs/news', None, 'xiaomimimo'),
    'Meituan LongCat': ('https://longcat.chat/platform/docs/change-log', None, 'meituan-longcat'),
    'Ant Group / InclusionAI': ('https://www.antgroup.com/en/news-media/press-releases', None, 'inclusionai'),
    '01.AI / Yi': ('https://www.01.ai/newsroom.html', None, '01-ai'),
    'Baichuan AI': (None, None, 'baichuan-inc'),
    'Baidu ERNIE': ('https://ernie.baidu.com/research/', None, None),
    'Huawei Pangu': ('https://www.huawei.com/en/news', None, None),
    'Yau Laboratory Alliance for Mathematics and Artificial Intelligence': (
        'https://www.yaumathai.cn/en/news', None, None),
    'MathonAI': ('https://mathonai.com/project', None, None),
}


def source_aliases(source):
    aliases = {'id:' + source['id'].casefold(), 'name:' + source['name'].casefold()}
    if source['url']:
        aliases.add('url:' + source['url'])
    # A legacy text can contain several leads (e.g. blog AND Bluesky handle).
    query = source.get('query', '')
    for candidate in re.findall(r'https?://[^\s;,)]+|@[A-Za-z0-9_.-]+(?:@[A-Za-z0-9.-]+)?', query):
        try:
            aliases.add('url:' + normalize_source_address(candidate)[1])
        except ValueError:
            pass
    return aliases


def matching_sources(entries, selector):
    key = source_text(selector, 'Selector', 8000).casefold()
    keys = {'id:' + key, 'name:' + key}
    try:
        keys.add('url:' + normalize_source_address(selector)[1])
    except ValueError:
        pass
    return [i for i, entry in enumerate(entries) if keys & source_aliases(source_view(entry))]


def save_sources(root, before, after):
    """Keep an immutable private backup before each actual change. Caller holds lock."""
    if before == after:
        return None
    for entry in after:
        source_view(entry)
    if len(after) > 500:
        raise ValueError('Maximum 500 sources')
    folder = root / 'private/source-backups'
    if folder.is_symlink():
        raise ValueError('symbolic link not allowed: source backup directory')
    folder.mkdir(mode=0o700, exist_ok=True)
    folder.chmod(0o700)
    fd, temporary = tempfile.mkstemp(prefix='sources-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-'),
                                     suffix='.json', dir=folder)
    with os.fdopen(fd, 'wb') as stream:
        stream.write((root / 'sources.json').read_bytes())
        stream.flush(); os.fchmod(stream.fileno(), 0o600); os.fsync(stream.fileno())
    private_files.atomic_write(root / 'sources.json', private_files.dumps(after))
    return Path(temporary)


def manage_sources(root, args):
    """List/add/edit/enable/disable; no model, browser, or remote write."""
    entries = read_sources(root)
    if args.list_sources:
        print('ID\tSTATE\tTYPE\tNAME\tURL / TEXT')
        for entry in entries:
            source = source_view(entry)
            print('\t'.join((source['id'], 'active' if source['enabled'] else 'inactive',
                             source['kind'], source['name'], source['url'] or source.get('query', ''))))
            if source['notes']:
                print('  Note: ' + source['notes'])
        return
    after = list(entries)
    if args.add_source is not None:
        address = args.add_source
        if address == '':
            if not sys.stdin.isatty():
                raise ValueError('--add-source without an address requires an interactive terminal')
            address = input('Public URL or Twitter/X @account: ').strip()
            if args.source_name is None:
                args.source_name = input('Name (optional): ').strip() or None
        kind, url = normalize_source_address(address, args.source_kind or 'auto')
        matches = matching_sources(entries, url)
        if matches:
            source = source_view(entries[matches[0]])
            print('Source already present: ' + source['id'] + ' — ' + source['name']
                  + ('' if source['enabled'] else ' (inactive; use --enable-source)'))
            return
        name = args.source_name or (urlsplit(url).path.rstrip('/').rsplit('/', 1)[-1] or urlsplit(url).hostname)
        identifier = source_id(url)
        used_ids = {source_view(entry)['id'] for entry in entries}
        suffix = 0
        while identifier in used_ids:
            suffix += 1
            identifier = source_id(url + '\n' + str(suffix))
        source = {'id': identifier, 'name': source_text(name, 'Name', 240),
                  'kind': kind, 'url': url, 'notes': source_text(args.source_note or '', 'Note', empty=True),
                  'enabled': True}
        after.append(source)
        message = 'Source added: '
    else:
        selector = args.update_source or args.disable_source or args.enable_source
        matches = matching_sources(entries, selector)
        if len(matches) != 1:
            raise ValueError('Source not found or ambiguous selector; use its ID from --list-sources')
        index = matches[0]
        source = source_view(entries[index])
        if args.disable_source:
            source['enabled'] = False
        elif args.enable_source:
            source['enabled'] = True
        else:
            if args.source_url is not None or args.source_kind is not None:
                address = args.source_url or source['url']
                if not address:
                    raise ValueError('A legacy source without URL requires --source-url')
                kind, url = normalize_source_address(address, args.source_kind or 'auto')
                other = matching_sources(entries, url)
                if any(i != index for i in other):
                    raise ValueError('This address already belongs to another source')
                source.update(kind=kind, url=url)
                source.pop('query', None)  # Explicit replacement of the legacy search lead.
            if args.source_name is not None:
                source['name'] = source_text(args.source_name, 'Name', 240)
            if args.source_note is not None:
                source['notes'] = source_text(args.source_note, 'Note', empty=True)
        # Do not silently rewrite a legacy query if only its name/note/state changes.
        after[index] = source
        message = 'Source updated: '
    backup = save_sources(root, entries, after)
    print(message + source['id'] + ' — ' + source['name'])
    if backup:
        print('Private backup: ' + str(backup))
    print('No Codex call. Future research runs will use the active sources; '
          'existing editions are not rewritten.')
