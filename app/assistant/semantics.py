"""Catalogue projections for the online interpreter. Never send the ledger or shop identity."""

import os
import unicodedata

from .words import remove_label


def enabled(key):
    if not key:
        return False
    if os.getenv("K_SERVICE") or os.getenv("TINKILI_MODE") == "cloud":
        return True
    return os.getenv("TINKILI_INTERPRETER", "semantic") == "semantic"


def canonical(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def candidates(text, products):
    raw = canonical(text)
    words = set(raw.split())

    def score(product):
        labels = [
            canonical(x)
            for x in (product["name"], *product.get("aliases", []), *product.get("labels", []))
            if x
        ]
        exact = max((len(x) for x in labels if remove_label(raw, x)[1]), default=0)
        overlap = max((len(words.intersection(x.split())) for x in labels), default=0)
        return exact, overlap

    return sorted(products, key=score, reverse=True)[:32]
