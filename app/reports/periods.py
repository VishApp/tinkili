"""Shared time windows for shop reports."""

import re

SPANS = {"day": 1, "yesterday": 1, "week": 7, "month": 30}
_PERIODS = {
    "day": r"\btoday(?:'s)?\b|\baaj\b|आज|ഇന്ന്|ഇന്നത്തെ|ഇന്നെത്ര|\binnu\b",
    "week": r"\b(?:week|weekly|7 days|hafte|hafta)\b|7 (?:दिन|ദിവസ)|सप्ताह|हफ्त|ആഴ്ച",
    "month": r"\b(?:month|monthly|30 days|mahina|mahine)\b|30 (?:दिन|ദിവസ)|महीन|माह|മാസ",
}


_WINDOW = (
    r"\b(?:yesterday|tomorrow|years?|yearly|annual|next|since|future|quarters?|fortnight|hours?|ago|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|kal|innale|naale|"
    r"january|february|march|april|june|july|august|september|october|november|december)\b|"
    r"\b(?:in|during|for|from) may\b|"
    r"\b(?:19|20)\d{2}\b|\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b|कल(?: |$)|ഇന്നലെ|ഇന്നലത്തെ|നാളെ"
)
_DURATION = r"(?:days?\b|din\b|ദിവസ\S*|दिन\S*)"
_TOMORROW = r"\b(?:tomorrow|next day|for today|naale|kal)\b|നാളെ\S*|कल(?= |$)"


def period_for(text):
    spans = [key for key, pattern in _PERIODS.items() if re.search(pattern, text)]
    if (
        len(spans) > 1
        or re.search(_WINDOW, text)
        or re.search(
            rf"\b(?:\d+|one|two|three|four|five|six|eight|nine|ten|fourteen|fifteen)\s*(?:{_DURATION}|weeks?\b|months?\b)",
            re.sub(rf"\b(?:7|30) {_DURATION}", "", text),
        )
    ):
        return None
    return spans[0] if spans else "day"


def restock_window(text):
    """A day in the sales reports and the default two-day buying plan are different windows."""
    durations = re.findall(rf"(?<!\w)(\d+|one|two|ഒരു|രണ്ട്|एक|दो)\s*{_DURATION}", text)
    horizons = set()
    for qty in durations:
        if qty in ("1", "one", "ഒരു", "एक"):
            horizons.add(1)
        elif qty in ("2", "two", "രണ്ട്", "दो"):
            horizons.add(2)
        elif qty in ("7", "30"):
            horizons.add(int(qty))
        else:
            return None
    if re.search(_TOMORROW, text):
        horizons.add(1)
    if re.search(_PERIODS["week"], text):
        horizons.add(7)
    if re.search(_PERIODS["month"], text):
        horizons.add(30)
    if len(horizons) > 1 or re.search(r"\b(?:last|past|previous)\b|കഴിഞ്ഞ|पिछल", text):
        return None
    remainder = re.sub(rf"{_TOMORROW}|\b(?:next|coming|upcoming)\b", "", text)
    remainder = re.sub(rf"(?<!\w)(?:\d+|one|two|ഒരു|രണ്ട്|एक|दो)\s*{_DURATION}", "", remainder)
    if not period_for(remainder):
        return None
    span = next(iter(horizons), 2)
    if span == 1:
        return {"horizon": 1}
    if span == 2:
        return {}
    return {"period": "week" if span == 7 else "month"}
