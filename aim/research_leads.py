"""Leads: results that a search or a source showed and that the engine left out, to be reviewed."""
import logging
import re
from urllib.parse import urlsplit

import digests
import engines
import private_files
import prompts
import source_list

MAX_REVIEW_LEADS = 16
MAX_TRACKED_LEADS = 48
LEAD_RETRY_DAYS = 7
# Flag topical results independently of the model's editorial choices. Include
# French, Spanish, and Chinese terms because snippets need not be English.
FORMALIZATION_LEAD = re.compile(
    r'\b(?:formal[ -]papers|lean\s*4|mathlib|paperlib|(?:auto)?formaliz\w*|formalisa\w*)\b|形式化', re.I)
NEW_WORK_LEAD = re.compile(
    r'\b(?:github|repositor\w*|releas\w*|announc\w*|publish\w*|publicó|publica\w*|'
    r'collection|dataset|launch\w*|introduc\w*)\b|发布|开源|公布', re.I)
MATH_RESEARCH_LEAD = re.compile(
    r'\b(?:mathemat\w*|maths?|théorème|teorema|theorems?|counterexamples?|proofs?|conjectures?|'
    r'olympiads?|number[- ]theory|combinator\w*|algebra\w*|geometr\w*|cryptograph\w*|'
    r'formal[ -]papers|lean\s*4|mathlib|paperlib|(?:auto)?formaliz\w*|formalisa\w*)\b'
    r'|数学|定理|猜想|反例|形式化|数论|几何|代数|密码学', re.I)
# Hosts of official articles that are not the host of a lab's page above.
OTHER_OFFICIAL_HOSTS = ('z.ai', 'stepfun.com', 'baichuan-ai.com')


def official_research_channel(url):
    """Recognize a known lab's official article, repository, or X post URL."""
    parts = urlsplit(url)
    host = (parts.hostname or '').removeprefix('www.')
    path = parts.path.lower().strip('/').split('/')
    for website, handle, org in source_list.PRIORITY_RESEARCH_CHANNELS.values():
        domain = (urlsplit(website or '').hostname or '').removeprefix('www.')
        if host and host in (domain, *OTHER_OFFICIAL_HOSTS) and parts.path.strip('/'):
            return True
        if host == 'github.com' and len(path) >= 2 and path[0] == org:
            return True
        if (host in ('x.com', 'twitter.com') and len(path) >= 3
                and path[0] == handle and path[1] == 'status'):
            return True
    return False


def official_x_leads(feeds, now):
    leads = []
    for feed in feeds:
        for post in feed['posts']:
            if official_research_channel(post['url']) and MATH_RESEARCH_LEAD.search(post['text']):
                leads.append({'url': post['url'], 'text': post['text'][:600],
                              'observed_at': now.isoformat(), 'origin': 'x'})
    return leads


def web_research_leads(events, now):
    leads = {}
    for result in engines.web_search_results(events):
        url = result.get('url')
        text = ' '.join(result[key] for key in ('title', 'snippet')
                        if isinstance(result.get(key), str))
        try:
            private_files.safe_url(url)
        except ValueError:
            continue
        if not ((official_research_channel(url) and MATH_RESEARCH_LEAD.search(text))
                or (FORMALIZATION_LEAD.search(text) and NEW_WORK_LEAD.search(text))):
            continue
        leads.setdefault(url, {'url': url, 'text': text[:600],
                               'observed_at': now.isoformat(), 'origin': 'web'})
    return list(leads.values())


def review_leads(root, config, prompt, digest, leads, gaps, now, logbase):
    """Check priority candidates in a second pass and surface unresolved leads."""
    if digest['status'] == 'failed':
        return digest, [], []
    published = {source['url'].rstrip('/') for item in digest['items'] for source in item['sources']}
    candidates = {}
    for lead in leads:
        url = lead['url'].rstrip('/')
        if url in published and (lead['origin'] == 'github' or official_research_channel(url)):
            continue
        earlier = candidates.setdefault(url, lead)
        if lead['observed_at'] < earlier['observed_at']:
            candidates[url] = dict(earlier, observed_at=lead['observed_at'])
    all_candidates = list(candidates.values())
    batch = all_candidates[:MAX_REVIEW_LEADS]
    pending = all_candidates[MAX_REVIEW_LEADS:MAX_TRACKED_LEADS]
    decisions = []
    if batch:
        by_id = {f'lead-{index}': lead for index, lead in enumerate(batch, 1)}
        review_prompt = prompt + prompts.LEAD_REVIEW_INSTRUCTIONS + private_files.dumps({'draft': digest, 'candidates': by_id})
        try:
            response = engines.run_engine(root, config, review_prompt, logbase, digests.LEAD_REVIEW_SCHEMA)
            revised = digests.clean_digest(response['digest'], now.date())
            digests.validate_digest(revised, now.date())
            if revised['status'] == 'failed' or (digest['items'] and not revised['items']):
                raise ValueError('lead review returned an unusable digest')
            # An invalid review is ignored: its lead stays pending.
            reviews = {}
            for review in response['reviews']:
                try:
                    digests.validate(review, digests.LEAD_REVIEW_SCHEMA['properties']['reviews']['items'], 'review')
                    if review['primary_url']:
                        private_files.safe_url(review['primary_url'])
                    reviews[review['id']] = review
                except (ValueError, KeyError) as exc:
                    logging.warning('Lead review ignored (%s)', exc)
            cited = {source['url'].rstrip('/') for item in revised['items'] for source in item['sources']}
            for identifier, lead in by_id.items():
                review = reviews.get(identifier)
                primary = review['primary_url'] if review else None
                if (not review or review['decision'] == 'pending' or not primary or
                        (review['decision'] == 'included' and primary.rstrip('/') not in cited)):
                    pending.append(lead)
                else:
                    decisions.append(dict(review, url=lead['url']))
            digest = revised
        except (OSError, RuntimeError, ValueError, KeyError, TypeError):
            logging.warning('Lead review failed. See %s.*', logbase)
            pending = all_candidates[:MAX_TRACKED_LEADS]
            decisions = []
    coverage = list(gaps)
    if len(all_candidates) > MAX_TRACKED_LEADS:
        coverage.append('Priority lead collection reached its tracking limit. Some leads were not retained.')
    if pending:
        # Only their number: these URLs come from search results and were not checked.
        coverage.append(f'{len(pending)} priority research lead(s) await primary-source review. '
                        'AIM will retry them in a later edition.')
    if coverage:
        digest = dict(digest, coverage=digest['coverage'][:60 - len(coverage)] + coverage)
    return digest, pending, decisions
