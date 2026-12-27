"""Typo-tolerant word matching over the labels of one authorized catalogue snapshot.

Every term comes from the supplied rows. Nothing here knows any product, language or synonym.
"""

import math
import re
import unicodedata
from collections import Counter, defaultdict

_SPLIT = re.compile(r"(?<=\d)(?=[^\W\d_])|(?<=[^\W\d_])(?=\d)")


def tokens(text):
    """Split on spaces and punctuation, and between digits and letters, keeping Indic marks."""
    out = []
    for raw in text.split():
        word = "".join(
            " " if unicodedata.category(c)[0] in "PSZ" and c not in "\u200c\u200d" else c
            for c in raw
        )
        for part in _SPLIT.sub(" ", word).split():
            out.append(part)
    return out


def _grams(word):
    padded = f"\x02{word}\x03"
    return {padded[i : i + 3] for i in range(len(padded) - 2)}


def _allowed(length):
    return 0 if length < 4 else 1 if length < 7 else 2


def distance(a, b, limit):
    """Optimal string alignment distance, abandoned once it exceeds the limit."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous2 = None
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cost = ca != cb
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost)
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                current[j] = min(current[j], previous2[j - 2] + 1)
        if min(current) > limit:
            return limit + 1
        previous2, previous = previous, current
    return previous[-1]


class Lexicon:
    """BM25-style scores where each query word may match a catalogue word with small typos."""

    def __init__(self, labels):
        self.size = len(labels)
        self.postings = defaultdict(set)
        df = Counter()
        for i, names in enumerate(labels):
            words = {w for name in names for w in tokens(name)}
            for w in words:
                self.postings[w].add(i)
            df.update(words)
        n = max(self.size, 1)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}
        self.grams = defaultdict(set)
        for w in self.idf:
            if len(w) >= 3 and not w.isdigit():
                for g in _grams(w):
                    self.grams[g].add(w)

    def expand(self, word):
        """Catalogue words this query word may denote, with a weight in (0, 1]."""
        found = {word: 1.0} if word in self.idf else {}
        if len(word) < 3 or word.isdigit():
            return found
        limit = _allowed(len(word))
        shared = Counter(w for g in _grams(word) for w in self.grams.get(g, ()))
        for other, common in shared.items():
            if other == word or common < 2:
                continue
            if limit:
                d = distance(word, other, limit)
                if d <= limit:
                    found[other] = max(found.get(other, 0), 1 - 0.2 * d)
                    continue
            # Unfinished or inflected words: a long shared start.
            stem = min(len(word), len(other))
            if (
                stem >= 4
                and other[:stem] == word[:stem]
                and stem / max(len(word), len(other)) >= 0.5
            ):
                found[other] = max(found.get(other, 0), 0.7)
        return found

    def score(self, text):
        """Return ({row: score}, coverage) where coverage is the matched share of query weight."""
        words = list(dict.fromkeys(tokens(text)))
        totals = defaultdict(float)
        possible = 0.0
        for word in words:
            matches = self.expand(word)
            if not matches:
                continue
            best = defaultdict(float)
            top = 0.0
            for other, weight in matches.items():
                value = self.idf[other] * weight
                top = max(top, value)
                for row in self.postings[other]:
                    best[row] = max(best[row], value)
            possible += top
            for row, value in best.items():
                totals[row] += value
        return dict(totals), possible

    def coverage(self, text):
        """Scores plus, per row, the share of all query words (unknown ones at full weight)."""
        totals, matched = self.score(text)
        unknown = max(self.idf.values(), default=1.0)
        weight = matched + unknown * sum(1 for w in set(tokens(text)) if not self.expand(w))
        return totals, {i: v / weight for i, v in totals.items()} if weight else {}
