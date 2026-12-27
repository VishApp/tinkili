"""Reversible surface forms built solely from current catalogue labels."""

import re
from collections import defaultdict

from .words import remove_label


def forms(label):
    tokens = label.split()
    for i, word in enumerate(tokens):
        if len(word) < 4 or not word.isascii() or not word.isalpha():
            continue
        if word.endswith("ies"):
            variants = [word[:-3] + "y"]
        elif word.endswith(("xes", "ches", "shes", "oes")):
            variants = [word[:-2]]
        elif word.endswith("s") and not word.endswith("ss"):
            variants = [word[:-1]]
        elif word.endswith("y") and word[-2] not in "aeiou":
            variants = [word[:-1] + "ies"]
        else:
            variants = [word + ("es" if word.endswith(("ch", "sh", "x", "ss")) else "s")]
        for variant in variants:
            yield " ".join([*tokens[:i], variant, *tokens[i + 1 :]])


def extend(cat, text):
    """Admit a form only when unique across the full store. Never mask a conflicting size."""
    variants = defaultdict(set)
    joins = defaultdict(set)
    words = text.split()
    for left, right in zip(words, words[1:]):
        if left.isalpha() and right.isalpha() and left not in cat.names and right not in cat.names:
            joins[left + right].add(f"{left} {right}")
    from .language import normalize

    canonical = {normalize(row["name"]) for row in cat.products}
    for label, ids in cat.names.items():
        if len(label) >= 4 and label in canonical:
            for split in joins.get(label, ()):
                if split not in cat.names:
                    variants[split].update(ids)
        terms = [label]
        base = re.sub(r"\s+\d+(?:\.\d+)?(?:[a-z]+)?(?:\s+[a-z]+)?$", "", label)
        if base != label and len(base) >= 3:
            terms.append(base)
        for term in terms:
            for candidate in (term, *forms(term)):
                if (
                    candidate not in cat.names
                    and candidate in text
                    and remove_label(text, candidate)[1]
                ):
                    variants[candidate].update(ids)
    for alias, ids in variants.items():
        cat.names[alias].update(ids)
