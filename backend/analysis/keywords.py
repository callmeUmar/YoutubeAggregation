"""Keywords: unigrams and bigrams, stop words removed, counted per comment.

`mentions(text, term)` is the ONE definition of "this comment mentions this
term". It decides both a keyword's count (`extract_keywords`) and the keyword
filter on `GET /analyses/{key}/comments`. A count shown on the dashboard
therefore always equals the evidence list's `total`.

Rules:
- Text is casefolded (lowercased). `’` counts as `'`. HTML entities are
  decoded. URLs, video timestamps and @mentions are removed (see `cleaning.py`).
- Tokens are whole words: runs of letters/digits, keeping inner apostrophes
  (`don't`).
- A candidate unigram is a token of 2+ characters that isn't all digits and
  isn't a stop word.
- A candidate bigram is two adjacent candidate unigrams that differ
  (`the audio quality` -> `audio quality`).
- `mentions(text, "a b")` is true when the words appear next to each other.
  For candidate terms this is exactly "the term was extracted from the text".
- `count` is the number of comments that mention the term, not occurrences.
- A period's keywords are the top 10 terms mentioned by at least 5 comments,
  ordered by count, then alphabetically.
"""

import re
from collections import Counter
from collections.abc import Sequence
from functools import lru_cache

from backend.analysis.cleaning import MENTION, strip_noise
from backend.analysis.types import CommentText, KeywordHit

MIN_MENTIONS = 5
TOP_N = 10

_TOKEN = re.compile(r"[^\W_]+(?:'[^\W_]+)*")

# scikit-learn's ENGLISH_STOP_WORDS (v1.9.1), copied so the API needs no sklearn.
# BSD-3-Clause, (c) the scikit-learn developers. tests/test_keywords.py checks it
# against sklearn when sklearn is installed.
SKLEARN_ENGLISH_STOP_WORDS = frozenset(
    """
    a about above across after afterwards again against all almost alone along already also although always am
    among amongst amoungst amount an and another any anyhow anyone anything anyway anywhere are around as at back
    be became because become becomes becoming been before beforehand behind being below beside besides between
    beyond bill both bottom but by call can cannot cant co con could couldnt cry de describe detail do done down
    due during each eg eight either eleven else elsewhere empty enough etc even ever every everyone everything
    everywhere except few fifteen fifty fill find fire first five for former formerly forty found four from front
    full further get give go had has hasnt have he hence her here hereafter hereby herein hereupon hers herself
    him himself his how however hundred i ie if in inc indeed interest into is it its itself keep last latter
    latterly least less ltd made many may me meanwhile might mill mine more moreover most mostly move much must my
    myself name namely neither never nevertheless next nine no nobody none noone nor not nothing now nowhere of
    off often on once one only onto or other others otherwise our ours ourselves out over own part per perhaps
    please put rather re same see seem seemed seeming seems serious several she should show side since sincere six
    sixty so some somehow someone something sometime sometimes somewhere still such system take ten than that the
    their them themselves then thence there thereafter thereby therefore therein thereupon these they thick thin
    third this those though three through throughout thru thus to together too top toward towards twelve twenty
    two un under until up upon us very via was we well were what whatever when whence whenever where whereafter
    whereas whereby wherein whereupon wherever whether which while whither who whoever whole whom whose why will
    with within without would yet you your yours yourself yourselves
    """.split()  # noqa: SIM905 (a word block is easier to check against the source than ~300 quoted strings)
)

# Filler that is everywhere in YouTube comments, plus contractions (our tokens
# keep apostrophes, which sklearn's tokenizer would have split off).
YOUTUBE_FILLER = frozenset(
    """
    video videos vid vids channel channels youtube youtuber watch watching watched views subscribe
    subscribed sub subs comment comments like likes liked just lol lmao lmfao rofl omg haha hahaha hahahaha xd
    oh ok okay yeah yes yep yup nah wow pls plz really actually literally gonna wanna gotta got getting gets
    know think thing things lot lots bro guys guy dude
    i'm i've i'd i'll you're you've you'd you'll he's she's it's we're we've we'll they're they've they'd
    that's there's what's who's let's here's don't doesn't didn't can't won't isn't aren't wasn't weren't
    couldn't shouldn't wouldn't haven't hasn't hadn't dont doesnt didnt wont isnt im ive youre thats
    """.split()  # noqa: SIM905 (a word block is easier to check against the source than ~300 quoted strings)
)

STOP_WORDS = SKLEARN_ENGLISH_STOP_WORDS | YOUTUBE_FILLER


@lru_cache(maxsize=4096)
def tokens(text: str) -> tuple[str, ...]:
    """Every whole-word token, in order (stop words included)."""
    cleaned = MENTION.sub(" ", strip_noise(text)).casefold().replace("’", "'")
    return tuple(_TOKEN.findall(cleaned))


def normalize_term(term: str) -> tuple[str, ...]:
    """A term (or a keyword filter value) as words: `" Audio  Quality"` -> `("audio", "quality")`."""
    return tuple(term.casefold().replace("’", "'").split())


def mentions(text: str, term: str) -> bool:
    """True if the comment text contains the term's words as consecutive whole words."""
    words = normalize_term(term)
    if not words:
        return False
    toks = tokens(text)
    n = len(words)
    return any(toks[i : i + n] == words for i in range(len(toks) - n + 1))


def _is_candidate(token: str) -> bool:
    return len(token) >= 2 and not token.isdigit() and token not in STOP_WORDS


def candidate_terms(text: str) -> set[str]:
    """The unigrams and bigrams this text can contribute to the keyword list."""
    toks = tokens(text)
    ok = [_is_candidate(t) for t in toks]
    terms = {t for t, keep in zip(toks, ok) if keep}
    terms.update(f"{a} {b}" for a, b, ka, kb in zip(toks, toks[1:], ok, ok[1:]) if ka and kb and a != b)
    return terms


def extract_keywords(
    comments: Sequence[CommentText], min_mentions: int = MIN_MENTIONS, top_n: int = TOP_N
) -> list[KeywordHit]:
    """Top `top_n` terms mentioned by at least `min_mentions` comments, with those comments' IDs."""
    counts: Counter[str] = Counter()
    for comment in comments:
        counts.update(candidate_terms(comment.text))
    eligible = [term for term, count in counts.items() if count >= min_mentions]
    top = sorted(eligible, key=lambda term: (-counts[term], term))[:top_n]

    # The IDs (and so the counts) come from `mentions`, the same function the
    # evidence filter uses. Comment-major order keeps `tokens` cache hits high.
    hits: dict[str, list[str]] = {term: [] for term in top}
    for comment in comments:
        for term in top:
            if mentions(comment.text, term):
                hits[term].append(comment.id)
    return [KeywordHit(term=term, comment_ids=tuple(hits[term])) for term in top]
