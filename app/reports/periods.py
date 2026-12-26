"""Shared time windows for shop reports."""

import re

SPANS = {"day": 1, "yesterday": 1, "week": 7, "month": 30}
_PERIODS = {
    "day": r"\btoday(?:'s)?\b|\baaj\b|आज|ഇന്ന്|ഇന്നത്തെ|ഇന്നെത്ര|\binnu\b",
    "week": r"\b(?:week|weekly|7 days|hafte|hafta)\b|7 (?:दिन|ദിവസ)|सप्ताह|हफ्त|ആഴ്ച",
    "month": r"\b(?:month|monthly|30 days|mahina|mahine)\b|30 (?:दिन|ദിവസ)|महीन|माह|മാസ",
}


_WINDOW = r"\b(?:yesterday|tomorrow|last year|next|since|future|quarter|hour|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|कल |ഇന്നലെ|നാളെ"


def period_for(text):
    spans = [key for key, pattern in _PERIODS.items() if re.search(pattern, text)]
    if (
        len(spans) > 1
        or re.search(_WINDOW, text)
        or re.search(
            r"\b\d+\s*(?:days?|weeks?|months?)\b", re.sub(r"\b(7|30) (?:days\b|दिन|ദിവസ)", "", text)
        )
    ):
        return None
    return spans[0] if spans else "day"
