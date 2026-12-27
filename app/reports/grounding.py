"""Check a proposed read against the user's dates, active selection and authorized ledger."""

import re

from app.assistant import questions
from app.assistant.words import remove_label
from app.shop.domain import check, norm

from . import balance_followup, periods
from .windows import LABEL

# Preserve the distinction between a rolling duration and a named calendar interval.
_CALENDAR = {
    "this": r"this|current|इस|इसका|ഈ|is",
    "last": r"last|previous|पिछले|पिछला|കഴിഞ്ഞ|pichle",
    "next": r"next|coming|अगले|अगला|അടുത്ത|agle",
}
_YESTERDAY = r"\b(?:yesterday|innale)\b|ഇന്നലെ|ഇന്നലത്തെ"
_COMPARE = r"\b(?:compare|comparison|versus|vs|compared)\b|താരതമ്യം|तुलना"
_FORECAST = {"forecast", "inventory", "restock"}
_HISTORY = {
    "units",
    "units_total",
    "items_sold",
    "top",
    "unsold",
    "slow",
    "revenue",
    "bills",
    "average_bill",
    "margin",
    "profit",
    "highest_profit",
    "lowest_profit",
    "cash",
    "online",
    "upi",
    "credit_sales",
    "collected",
}
_BAD_WINDOW = (
    "I couldn't verify the reporting dates. Choose one calendar week, month or supported duration."
)


def _calendar(text):
    for prefix, qualifier in _CALENDAR.items():
        for part in ("week", "month"):
            # A calendar qualifier must directly modify the date unit. In particular,
            # 'last 30 days' and 'last month' should never become the same date range.
            units = (
                r"week\b|हफ्त|हफ़्त|सप्ताह|ആഴ്ച|hafte\b"
                if part == "week"
                else r"month\b|महीन|माह|മാസ|mahine\b"
            )
            if re.search(rf"(?<!\w)(?:{qualifier}) +(?:{units})", text):
                yield f"{prefix}_{part}"


def explicit_period(text, compare=False):
    text = questions.clean(text)
    if re.search(
        r"\b(?:day before yesterday|overmorrow|fortnight|quarters?|years?|hours?|since|ago)\b", text
    ):
        raise ValueError(_BAD_WINDOW)
    values = set(_calendar(text))
    if re.search(_YESTERDAY, text):
        values.add("yesterday")
    if re.search(periods._PERIODS["day"], text):
        values.add("day")
    if re.search(r"(?<!\w)(?:kal|कल)(?!\w)", text):
        values.add("yesterday")
    for key in ("week", "month"):
        if not any(value.endswith("_" + key) for value in values) and re.search(
            periods._PERIODS[key], text
        ):
            values.add(key)
    if compare and values <= {"day", "yesterday"} and "yesterday" in values:
        return "day"
    if (
        compare
        and len(values) == 2
        and any(values == {f"this_{k}", f"last_{k}"} for k in ("week", "month"))
    ):
        return next(v for v in values if v.startswith("this_"))
    if len(values) > 1 or re.search(r"\b\d+\s+(?:weeks?|months?)\b", text):
        raise ValueError(_BAD_WINDOW)
    # An unsupported date must not be silently ignored just because the model returned day.
    remainder = re.sub(_YESTERDAY + r"|(?<!\w)(?:kal|कल)(?!\w)", "", text)
    if re.search(periods._WINDOW, remainder):
        raise ValueError(_BAD_WINDOW)
    for length in re.findall(rf"(?<!\w)(\d+)\s*{periods._DURATION}", text):
        check(length in ("7", "30"), _BAD_WINDOW)
    return next(iter(values), None)


def _entries(shop, text):
    labels = {}
    for record in shop["accounts"].values():
        for name in [record["name"], *record.get("aliases", [])]:
            labels.setdefault(questions.clean(name), []).append(record)
    entries = {}
    for label in sorted(labels, key=len, reverse=True):
        text, hits = remove_label(text, label)
        if hits:
            entries.update((entry["id"], entry) for entry in labels[label])
    return list(entries.values())


def _credit(action, text, shop):
    unknown = "Which account? Use the full name shown in Credit."
    named = balance_followup.named(text)
    rows = _entries(shop, text)
    role = named[0] if named else None
    if named:
        rows = [
            row
            for row in rows
            if any(
                questions.clean(v) == questions.clean(named[1])
                for v in [row["name"], *row.get("aliases", [])]
            )
        ]
        check(rows, unknown)
    if role is None:
        if balance_followup.direction_conflict(text, "customer"):
            role = "supplier"
        elif balance_followup.direction_conflict(text, "supplier"):
            role = "customer"
    if role and rows:
        rows = [row for row in rows if row["kind"] == role]
        check(rows, "Check whether you mean a customer or a supplier.")
    if action.get("scope") == "pending":
        check(not rows, "Ask for all pending requests, or ask about one account balance.")
        return action
    claims = [action[k] for k in ("supplier", "customer") if action.get(k)]
    check(
        len(claims) <= 1 and len(rows) <= 1,
        "Choose a single account and whether it is a customer or supplier.",
    )
    if rows:
        entry = rows[0]
        names = {norm(v) for v in [entry["name"], entry["id"], *entry.get("aliases", [])]}
        check(not claims or norm(claims[0]) in names, unknown)
        return {"type": "query", "topic": "credit", entry["kind"]: entry["id"]}
    check(not claims and not named, unknown)
    if role:
        action["scope"] = role
    return action


def _ctx(context):
    if hasattr(context, "model_dump"):
        return context.model_dump(exclude_none=True)
    return context or {}


def _product_refs(shop, text):
    labels = {}
    for p in shop["products"].values():
        for name in [p["name"], *p.get("aliases", [])]:
            labels.setdefault(questions.clean(name), set()).add(p["id"])
    found = set()
    for label in sorted(labels, key=len, reverse=True):
        text, count = remove_label(text, label)
        if count:
            found.update(labels[label])
    return found


def refers_to_item(text):
    return bool(re.search(r"\b(?:it|that|same|those|them|this)\b", text))


def ground(action, text, shop, context=None):
    """Return a new report selection. No model output can mutate the input snapshot."""
    result = dict(action)
    if result.get("type") != "query":
        return result
    text = questions.clean(text)
    ctx = _ctx(context)
    prev = ctx.get("kind")
    if prev == "sales":
        prev = ctx.get("metric", "revenue")
    topic = result["topic"]
    check(topic in questions.TOPICS, "Choose a shop report.")
    if topic == "today":
        topic = "revenue"
    if topic == "advice":
        check(
            re.search(questions._SALES, text) or re.search(questions._STOCK, text),
            "I can help with your shop’s stock and sales. Use the shopping page to look for other stores.",
        )
    if (
        topic in ("stock", "restock", "inventory", "out")
        and re.search(questions._STOCK, text)
        and re.search(questions._BUY, text)
    ):
        topic = "inventory"
    if topic in ("order_collected", "order_delivery") and re.search(r"\bdeliver\w*\b", text):
        topic = "order_delivery"
    compare = bool(re.search(_COMPARE, text)) or result.get("view") == "compare"
    if compare:
        result["view"] = "compare"

    calendar = set(_calendar(text))
    future = bool(re.search(r"\b(?:next|coming|tomorrow|upcoming)\b|നാളെ|അടുത്ത|अगले", text))
    if topic in {"units", "revenue", "items_sold", "units_total"} and future:
        topic = "forecast"
    if topic in _FORECAST:
        if topic == "forecast" and calendar:
            check(len(calendar) == 1 and next(iter(calendar)).startswith("next_"), _BAD_WINDOW)
            result["period"] = calendar.pop()
            result.pop("horizon", None)
        else:
            window = periods.restock_window(text)
            check(window is not None, questions.HORIZON)
            if window or re.search(r"\b(?:2|two) days?\b", text):
                result.pop("horizon", None)
                result["period"] = "day"
                result.update(window)
            elif result.get("period") not in ("day", "week", "month", None):
                raise ValueError(questions.HORIZON)
    elif topic != "expiry":
        period = explicit_period(text, compare)
        if period:
            result["period"] = period
        check(result.get("period", "day") in LABEL, _BAD_WINDOW)
        if prev and prev != "credit":
            # A date-only selection changes the time window, never the active SKU or metric.
            date_only = (
                period
                and not re.search(
                    questions._SALES + "|" + questions._STOCK + "|" + questions._BUY, text
                )
                and not re.search(
                    r"\b(?:profit|margin|cash|upi|bills?|orders?|credit|units?|price|balance|revenue|top|slow|unsold)\b|ലാഭ|मुनाफ|लाभ",
                    text,
                )
            )
            if date_only and prev in _HISTORY and topic in _HISTORY:
                topic = prev
                if ctx.get("item"):
                    result["item"] = ctx["item"]
            elif (
                not period
                and prev in _HISTORY
                and topic in _HISTORY
                and (
                    topic in {"highest_profit", "lowest_profit"}
                    or (len(text.split()) <= 5 and not re.search(questions._SALES, text))
                )
            ):
                result["period"] = ctx.get("period", "day")
    if topic in {"highest_profit", "lowest_profit"}:
        if result.get("item") == ctx.get("item"):
            result.pop("item", None)
    if topic in {"stock", "price", "out", "list", "credit", "advice", "help"}:
        if prev in _HISTORY and not period and result.get("period") == ctx.get("period"):
            result["period"] = "day"
        check(
            result.get("period", "day") == "day",
            "Only the current record is available for this question.",
        )
    if topic == "credit":
        return _credit(result, text, shop)
    if topic in questions.PRODUCT or topic in {"items_sold", "revenue", "units_total"}:
        refs = _product_refs(shop, text)
        if len(refs) == 1:
            item = next(iter(refs))
            if topic in {"items_sold", "revenue", "units_total"}:
                topic = "units"
            result["item"] = item
        elif len(refs) > 1:
            raise ValueError("Choose one product and pack for this report.")
        elif (
            not result.get("item") and ctx.get("item") in shop["products"] and refers_to_item(text)
        ):
            result["item"] = ctx["item"]
        if result.get("item") and topic in {"items_sold", "revenue", "units_total"}:
            topic = "units"
    result["topic"] = topic
    return result


def reusable(text, recipe):
    if recipe.get("topic") in {"help", "credit", "advice", "forecast"}:
        return False
    try:
        if recipe.get("topic") in _FORECAST:
            return questions.matches_window(questions.clean(text), recipe)
        when = explicit_period(text, recipe.get("view") == "compare")
        return not when or when == recipe.get("period", "day")
    except ValueError:
        return False


def follow_up(text, context, shop):
    """Only resolve unambiguous slot changes without asking the model to infer a new intent."""
    ctx = _ctx(context)
    if not ctx or ctx["kind"] == "credit":
        return None
    topic = ctx.get("metric", "revenue") if ctx["kind"] == "sales" else ctx["kind"]
    raw = questions.clean(text)
    if topic in _HISTORY or topic in questions.ORDER_TOPICS:
        remaining = re.sub(
            r"^(?:(?:and|for|what about|how about|show me|the|और|പിന്നെ|അപ്പോൾ) )+", "", raw
        )
        remaining = re.sub(r" (?:too|also|please)$", "", remaining)
        if len(remaining.split()) <= 4 and re.fullmatch(
            r"(?:(?:this|last|past|previous|current) )?(?:today|yesterday|week|month|7 days|30 days)"
            r"|(?:ഇന്ന്|ഇന്നലെ|(?:ഈ|കഴിഞ്ഞ) (?:മാസം|ആഴ്ച))|(?:आज|कल|(?:इस|पिछले) (?:हफ्ते|महीने))",
            remaining,
        ):
            period = explicit_period(remaining)
            if not period:
                return None
            selection = {"type": "query", "topic": topic, "period": period}
            if ctx.get("item"):
                selection["item"] = ctx["item"]
            return selection
    if topic not in questions.PRODUCT and topic != "revenue":
        return None
    from app.assistant.language import Catalog, _Unclear

    label = re.sub(r"^(?:and|what about|how about|only|just|और|പിന്നെ|അപ്പോൾ) ", "", raw)
    if label == raw:
        return None
    try:
        item = Catalog(list(shop["products"].values()), []).item(label)
    except _Unclear:
        return None
    if not item:
        return None
    return {
        "type": "query",
        "topic": "units" if topic == "revenue" else topic,
        "item": item,
        "period": ctx["period"],
        **({"horizon": ctx["horizon"]} if ctx.get("horizon") else {}),
    }
