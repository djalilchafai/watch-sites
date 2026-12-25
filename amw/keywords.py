"""Weighted keywords drawn from an author's titles and abstracts."""

from collections import Counter
import re

# A high keyword occurs in at least a tenth of the papers and in three papers,
# a medium keyword in at least a twentieth of the papers and in two papers.
HIGH_SHARE, HIGH_PAPERS = 0.10, 3
MEDIUM_SHARE, MEDIUM_PAPERS = 0.05, 2
# A keyword is specific to the author: its share of the author's papers is at
# least this many times its share of the background papers.
HIGH_LIFT = 20
MEDIUM_LIFT = 10
# Keep at most this many keywords of each level, the heaviest first.
HIGH_COUNT = 20
MEDIUM_COUNT = 30

# Common English words and the filler of abstracts, in the singular.
STOPWORDS = frozenset("""
a about above after again against all also although among an and any are as at
be because been before being below between both but by can cannot could did do
does doing done down due during each either even ever every few for from
further had has have having he her here hers him his how however i if in into
is it its itself let may me might more most much must my neither no nor not now
of off on once one only onto or other our ours out over own per rather same
shall she should since so some such than that the their them then there thereby
therefore these they this those through thus to too two under until up upon us
very via was we were what when where whether which while who whom whose why
will with within without would yet you your

able according addition allow along already analysis application apply approach
arbitrary argument article associated assume assumption based basic behavior
behaviour called case certain class close common compute concerning condition
consider considered consequence construct construction context corresponding
define defined denote depend depending describe description detail different
discuss easy enough establish established example exist existence explicit
extend extension fact family first fixed follow following form formula
framework full general generalization generalize give given good hand hence
hold idea important include including indeed instance interest interesting
introduce introduced involve key kind know known large later lead least like
main make many mean method moreover natural naturally near necessary need new
non note notion novel number obtain obtained often order paper part particular
place point possible present previous previously problem proof property propose
proposed prove proved provide provided question rate recent recently related
relation respect respectively result review rigorous satisfy second section see
setting several show shown similar simple small special specific standard still
study studied sufficient sufficiently suitable technique term theorem theory
three together tool type use used using valid value version way well whole work

additional appear contained converge distributed identically long necessarily
occur self tend
""".split())


def singular(word):
    """Drop a plural ending, as amw.keyword_pattern accepts one."""
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-2] if word.endswith(("ses", "xes", "zes", "ches", "shes")) else word[:-1]
    return word


def phrases(text):
    """Return the two-word and three-word phrases of a normalized text.

    Each phrase is a pair: the phrase with its last word in the singular, and
    the phrase as written. Formulas, punctuation, stopwords, and short or
    non-alphabetic words end a phrase.
    """
    text = re.sub(r"\$[^$]*\$|\\[a-z]+", " . ", text)
    found = set()
    run = []
    for token in re.findall(r"[^\W_]+|[^\w\s]|_", text) + ["."]:
        if len(token) > 2 and token.isalpha() and token not in STOPWORDS \
                and singular(token) not in STOPWORDS:
            run.append(token)
            continue
        for size in (2, 3):
            for start in range(len(run) - size + 1):
                words = run[start:start + size]
                found.add((" ".join(words[:-1] + [singular(words[-1])]), " ".join(words)))
        run = []
    return found


def weighted_keywords(texts, background):
    """Return (high, medium): lists of (phrase, weight), heaviest first.

    The weight of a two-word phrase is the number of texts that contain it.
    Each text is the normalized title and abstract of one paper of the author.
    The background texts, recent papers of the same field, tell a phrase that
    is specific to the author from one that is frequent everywhere.
    """
    common = Counter()
    for text in background:
        common.update({phrase for phrase, _ in phrases(text)})
    weights = Counter()
    written = {}
    for text in texts:
        found = phrases(text)
        weights.update({phrase for phrase, _ in found})
        for phrase, form in found:
            # Keep the shortest written form: keyword patterns accept its plural.
            written[phrase] = min(written.get(phrase, form), form, key=lambda f: (len(f), f))

    # Drop a fragment of a longer phrase, such as "time white" in "space time
    # white noise": nearly all its occurrences lie in a three-word phrase whose
    # other half is more frequent. Between equal halves, keep the first.
    fragments = set()
    for phrase, weight in weights.items():
        words = phrase.split()
        if len(words) == 3:
            first, last = f"{words[0]} {singular(words[1])}", " ".join(words[1:])
            for part, other in ((first, last), (last, first)):
                if weight >= 0.8 * weights[part] and (
                        weights[other] > weights[part]
                        or weights[other] == weights[part] and part == last):
                    fragments.add(part)

    def lift(phrase):
        share = weights[phrase] / len(texts)
        return share / ((common[phrase] + 1) / (len(background) + 1))

    ranked = sorted(
        ((written[phrase], weight, lift(phrase)) for phrase, weight in weights.items()
         if len(phrase.split()) == 2 and phrase not in fragments),
        key=lambda item: (-item[1], item[0]),
    )
    high_weight = max(HIGH_PAPERS, HIGH_SHARE * len(texts))
    medium_weight = max(MEDIUM_PAPERS, MEDIUM_SHARE * len(texts))
    high = [(word, weight) for word, weight, specific in ranked
            if weight >= high_weight and specific >= HIGH_LIFT][:HIGH_COUNT]
    medium = [(word, weight) for word, weight, specific in ranked
              if weight >= medium_weight and specific >= MEDIUM_LIFT
              and (word, weight) not in high][:MEDIUM_COUNT]
    return high, medium
