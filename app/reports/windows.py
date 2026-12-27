"""Indian business-day boundaries. Calendar periods and rolling windows are distinct."""

import calendar
from datetime import date, timedelta
from typing import Literal, get_args

Period = Literal[
    "day",
    "week",
    "month",
    "yesterday",
    "this_week",
    "last_week",
    "this_month",
    "last_month",
    "next_week",
    "next_month",
]
PERIODS = get_args(Period)
LABELS = {
    "day": ("Today", "ഇന്ന്", "आज"),
    "yesterday": ("Yesterday", "ഇന്നലെ", "कल"),
    "week": ("Last 7 days", "കഴിഞ്ഞ 7 ദിവസം", "पिछले 7 दिन"),
    "month": ("Last 30 days", "കഴിഞ്ഞ 30 ദിവസം", "पिछले 30 दिन"),
    "this_week": ("This week so far", "ഈ ആഴ്ച ഇതുവരെ", "इस हफ़्ते अब तक"),
    "last_week": ("Last week", "കഴിഞ്ഞ ആഴ്ച", "पिछले हफ़्ते"),
    "this_month": ("This month so far", "ഈ മാസം ഇതുവരെ", "इस महीने अब तक"),
    "last_month": ("Last month", "കഴിഞ്ഞ മാസം", "पिछले महीने"),
}
LABEL = {k: v[0] for k, v in LABELS.items()}


def bounds(day, period, *, complete=False):
    """Return inclusive end date and number of days. Week starts on Monday."""
    today = date.fromisoformat(day)
    end = today
    if period == "yesterday":
        return (today - timedelta(days=1)).isoformat(), 1
    if period in ("day", "week", "month"):
        if complete and period != "day":
            end -= timedelta(days=1)
        return end.isoformat(), {"day": 1, "week": 7, "month": 30}[period]
    if period in ("this_month", "last_month"):
        if period == "last_month":
            end = today.replace(day=1) - timedelta(days=1)
        start = end.replace(day=1)
    elif period in ("this_week", "last_week"):
        start = today - timedelta(days=today.weekday())
        if period == "last_week":
            end = start - timedelta(days=1)
            start -= timedelta(days=7)
    else:
        raise ValueError("Choose a supported reporting period.")
    if complete and end == today:
        end -= timedelta(days=1)
        if end < start:
            raise ValueError("There are no complete days yet in this period.")
    return end.isoformat(), (end - start).days + 1


def forecast_window(day, period, horizon=None):
    today = date.fromisoformat(day)
    if period == "next_month":
        first = today.replace(day=1) + timedelta(
            days=calendar.monthrange(today.year, today.month)[1]
        )
        return (first - today).days, calendar.monthrange(first.year, first.month)[1]
    if period == "next_week":
        return 7 - today.weekday(), 7
    if period not in ("day", "week", "month"):
        raise ValueError("Choose a future period for a demand forecast.")
    return 1, horizon or {"day": 2, "week": 7, "month": 30}[period]


def comparison(day, period):
    """Two inclusive ranges. Whole rolling days, or matching positions in calendar periods."""
    end, span = bounds(day, period, complete=True)
    start = date.fromisoformat(end) - timedelta(days=span - 1)
    previous_end = start - timedelta(days=1)
    if period in ("this_month", "last_month"):
        # The same number of days starting on the first of each month. Do not spill
        # into March when the prior month is February.
        span = min(span, previous_end.day)
        end = (start + timedelta(days=span - 1)).isoformat()
        previous_end = previous_end.replace(day=span)
    elif period == "this_week":
        previous_end = date.fromisoformat(end) - timedelta(days=7)
    return end, previous_end.isoformat(), span
