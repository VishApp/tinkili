"""Pack sizes stated in text, converted to base units for compatibility checks only."""

import re
from decimal import Decimal, InvalidOperation

from .lexical import tokens

_SCALE = {
    "g": ("mass", 1),
    "gm": ("mass", 1),
    "gms": ("mass", 1),
    "gram": ("mass", 1),
    "grams": ("mass", 1),
    "ग्राम": ("mass", 1),
    "ഗ്രാം": ("mass", 1),
    "kg": ("mass", 1000),
    "ml": ("volume", 1),
    "മില്ലി": ("volume", 1),
    "मिली": ("volume", 1),
    "litre": ("volume", 1000),
}


def _unit(word):
    from .product_guide import _UNIT

    if word in _SCALE:
        return _SCALE[word]
    canonical = _UNIT.get(word)
    if canonical in _SCALE:
        return _SCALE[canonical]
    return None


def sizes(text):
    """Set of (dimension, amount) pairs for every number directly followed by a mass or volume."""
    found = set()
    fraction = re.compile(r"(\d+)\s*/\s*(\d+)\s*([^\W\d_]+)")
    for match in fraction.finditer(text.casefold()):
        unit = _unit(match[3])
        if unit and int(match[2]):
            found.add((unit[0], Decimal(match[1]) / Decimal(match[2]) * unit[1]))
    words = tokens(fraction.sub(" ", text.casefold()))
    for i, word in enumerate(words[:-1]):
        try:
            amount = Decimal(word.replace(",", "."))
        except InvalidOperation:
            continue
        unit = _unit(words[i + 1])
        if unit:
            found.add((unit[0], amount * unit[1]))
    return found


def compatibility(query, label):
    """1 when sizes agree or nothing is stated, 0 when the label states only other sizes."""
    wanted = sizes(query)
    if not wanted:
        return 1
    offered = sizes(label)
    if not offered:
        return 0.5
    if wanted & offered:
        return 1
    dims = {d for d, _ in wanted}
    return 0 if any(d in dims for d, _ in offered) else 0.5
