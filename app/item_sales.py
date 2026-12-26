"""Read-only questions about units actually recorded by the current shop."""

import re

from .domain import check, day_after, norm, product
from .words import remove_label

_PERIODS = {
    "day": r"\btoday(?:'s)?\b|\baaj\b|आज|ഇന്ന്|ഇന്നത്തെ|ഇന്നെത്ര|\binnu\b",
    "week": r"\b(?:week|weekly|7 days|hafte|hafta)\b|7 (?:दिन|ദിവസ)|सप्ताह|हफ्त|ആഴ്ച",
    "month": r"\b(?:month|monthly|30 days|mahina|mahine)\b|30 (?:दिन|ദിവസ)|महीन|माह|മാസ",
}
_COUNT = r"\b(?:how many|how much|number of|quantity|count|kitn[aei]|ethra)\b|कितन|എത്ര"
_SOLD = r"\b(?:sold|sell|selling|bike|bika|biki|becha|beche|vittu|vittathu)\b|बेच|बिक[ेीा]|വിറ്റ|വിൽക്ക"
_WINDOW = r"\b(?:yesterday|tomorrow|last year|next|since|future|quarter|hour|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|कल |ഇന്നലെ|നാളെ"


def _period(text):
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


def _find_item(text, cat, *, strict=False):
    found = set()
    remainder = text
    for name in sorted(cat.names, key=len, reverse=True):
        if name not in remainder:
            continue
        remainder, count = remove_label(remainder, name)
        if count:
            found.add(cat.item(name))
    if len(found) != 1 or re.search(r"\d", re.sub(r"\b(7|30) (?:days\b|दिन|ദിവസ)", "", remainder)):
        return None, bool(found)
    if strict or re.search(r"\bhow (?:many|much)\b", text):
        allowed = set(
            (
                "how many much of did do i we you have has had they can could please tell me give us "
                "what about summary report brief "
                "sell sold selling got get gets sale sales today s so far is are was were been this in for "
                "the our shop store last actually just like okay ok well also kindly now till until "
                "past week month days day during total number quantity from show as a graph chart "
                "pack packs packet packets bottles bottle pieces piece units unit boxes box loaf loaves "
                "bags bag kg kilograms kilos grams litres liters dozen cartons carton pouches pouch pkts pkt"
            ).split()
        )
        if set(re.findall(r"[a-z]+", remainder)) - allowed:
            return None, True
    return found.pop(), True


def sold_query(text, cat):
    counted = bool(re.search(_COUNT, text))
    sold = bool(re.search(_SOLD, text))
    # A short report such as "milk packets sold today" needs a catalogue match.
    # Leave explicit sales, generic summaries and numeric commands to the main parser.
    short = not (counted and sold)
    if short and (
        not re.search(r"\b(?:sold|sales)\b", text)
        or re.match(r"^(?:sold|sell|sale|bill|record|add) ", text)
        or (not counted and re.search(r"\b\d+\b", re.sub(r"\b(?:7|30) days\b", "", text)))
    ):
        return None
    if re.search(r"\b(?:most|best|least|top|slow|bills?|orders?|customers?|profit)\b", text):
        return None
    item, named = _find_item(text, cat, strict=short)
    if short and not named:
        return None
    if not (period := _period(text)):
        return {"type": "clarify", "message": "Choose today, the last 7 days or the last 30 days."}
    if not item and re.fullmatch(
        r"(?:(?:today|aaj) )?how much (?:did|have) (?:i|we) (?:sell|sold)"
        r"(?: (?:(?:in|for) )?(?:the )?(?:this |last |past )?(?:today|week|month|7 days|30 days))?"
        r"|आज कितना बिका|ഇന്ന് എത്ര വിറ്റു",
        text,
    ):
        return None
    if not item or re.search(
        r"\b(?:and|or|aur|except|excluding|online|offline|cash|upi|credit|before|after)\b", text
    ):
        return {"type": "clarify", "message": "Which product? Give one exact pack name."}
    return {"type": "query", "topic": "units", "item": item, "period": period}


def units_answer(shop, action, day):
    pack = product(shop, action.get("item"))
    period = action.get("period", "day")
    spans = {"day": (1, "Today"), "week": (7, "Last 7 days"), "month": (30, "Last 30 days")}
    check(period in spans, "Choose today, the last 7 days or the last 30 days.")
    days, label = spans[period]
    dates = [day_after(day, -offset) for offset in reversed(range(days))]
    series = []
    for date in dates:
        record = shop["days"].get(date)
        value = record["units"].get(pack["id"], 0) if record else None
        series.append({"label": date, "value": value})
    count = sum(point["value"] or 0 for point in series)
    unit = pack["unit"]
    amount = _amount(unit, count)
    return {
        "kind": "answer",
        "title": f"{pack['name']} · {amount} sold",
        "lines": [f"{label} · Confirmed sales and completed pickups"],
        "period": period,
        "tab": "today",
        "insight": {
            "kind": "units",
            "period": period,
            "item": pack["id"],
            "product": pack["name"],
            "unit": unit,
            "sold": count,
            "series": series,
        },
    }


def _amount(unit, count):
    singular = {"pack": "packet", "piece": "piece", "loaf": "loaf"}.get(unit, unit)
    plural = {
        "loaf": "loaves",
        "box": "boxes",
        "packet": "packets",
        "piece": "pieces",
        "bag": "bags",
        "bottle": "bottles",
    }.get(singular, singular)
    return f"{count} {singular if count == 1 else plural}"


def spoken_units(insight):
    when = {"day": "today", "week": "in the last seven days", "month": "in the last thirty days"}
    amount = _amount(insight["unit"], insight["sold"])
    return f"You sold {amount} of {insight['product']} {when[insight['period']]}."


def follow_up(text, context):
    text = text.strip(" .!?।")
    period = context.period
    if context.kind == "units" and not context.item:
        return None
    item = (
        {"item": context.item}
        if context.item and context.kind in {"units", "inventory", "stock", "restock", "profit"}
        else {}
    )
    if item and re.fullmatch(
        r"(?:and )?(?:how many (?:are )?left|how much is left|what is left|"
        r"how many (?:are |do (?:i|we) have )?(?:still )?in stock|what about stock|stock|"
        r"ഇനി എത്ര (?:ബാക്കിയുണ്ട്|ഉണ്ട്)|എത്ര ബാക്കിയുണ്ട്|कितना बचा है|कितने बचे हैं)",
        text,
    ):
        return {"type": "query", "topic": "stock", **item}
    if item and re.fullmatch(
        r"(?:ഇനി |അത് )?എത്ര (?:വാങ്ങണം|എടുക്കണം|റീഫിൽ ചെയ്യണം)|कितना (?:मंगाना|खरीदना) चाहिए", text
    ):
        return {"type": "query", "topic": "restock", **item}
    if re.fullmatch(
        r"(?:and |so )?(?:how much (?:of (?:it|that) )?should (?:i|we) (?:buy|restock|order)"
        r"|what (?:should|do) (?:i|we) (?:need to )?restock|restock(?: it| that)?"
        r"|how much (?:do we need )?to restock)(?: for (?:the )?next 30 days)?",
        text,
    ):
        result = {"type": "query", "topic": "restock", **item}
        if "30 days" in text:
            result["period"] = "month"
        return result
    if re.fullmatch(
        r"(?:and |what about |how about |show (?:me )?|compare (?:with )?)?"
        r"(?:(?:for |in )?(?:the )?(?:this |last |past )?(?:today|week|month|7 days|30 days)"
        r"|आज|इस हफ्ते|इस महीने|पिछले 7 दिन|पिछले 30 दिन|ഇന്ന്|ഈ ആഴ്ച|ഈ മാസം"
        r"|കഴിഞ്ഞ 7 ദിവസം|കഴിഞ്ഞ 30 ദിവസം)(?: too| also)?",
        text,
    ):
        period = _period(text)
    elif not re.fullmatch(
        r"(?:please )?(?:show (?:me )?)?(?:(?:it|this|that|the same|these) )?"
        r"(?:(?:in|as|on) )?(?:a |the )?(?:bar |sales )?(?:graph|chart)(?: please)?",
        text,
    ):
        return None
    if not period:
        return None
    topic = (context.metric or "revenue") if context.kind == "sales" else context.kind
    if topic in {"stock", "out"}:
        return {
            "type": "clarify",
            "message": "Stock is available for right now. Ask for a restock estimate for a future period.",
        }
    display = {"view": context.view} if getattr(context, "view", None) else {}
    return {"type": "query", "topic": topic, "period": period, **item, **display}


def wants_advice(text):
    return bool(
        re.search(
            r"\b(?:(?:improve|grow|boost|increase|raise)(?: my| our| store| shop| the)* sales"
            r"|sell more|(?:how|where) (?:can|should|do) (?:i|we) improve(?: my shop| our shop)?$"
            r"|(?:tips|suggestions|recommendations) (?:to|for) (?:my shop|our shop|today|sales)"
            r"|what (?:should|can) (?:i|we) (?:do|improve) (?:today|next))\b"
            r"|बिक्री (?:कैसे )?बढ़|വിൽപ്പന (?:എങ്ങനെ )?കൂട്ട|ബിസിനസ് മെച്ചപ്പെടുത്ത",
            text,
        )
    )


def advice(public, lang="en"):
    code = lang.lower().split("-")[0]
    ml = code == "ml"
    native = []
    tips = []
    replenished = False
    for kind in ("demand", "out", "restock", "slow"):
        rows = [row for row in public["insights"] if row["kind"] == kind]
        if not rows:
            continue
        row = max(rows, key=lambda r: r["qty"])
        if kind in ("out", "restock"):
            if replenished:
                continue
            pack = next(p for p in public["products"] if p["id"] == row["id"])
            if pack["suggested"]:
                tips.append(f"Replenish {pack['name']} · {pack['reason']}")
                replenished = True
                native.append(
                    f"{pack['name']} ഇപ്പോൾ {pack['qty']} എണ്ണമുണ്ട്. അടുത്ത 2 ദിവസത്തേക്ക് {pack['suggested']} എണ്ണം കൂടി വാങ്ങാം."
                    if ml
                    else f"{pack['name']} अभी {pack['qty']} हैं। अगले 2 दिन के लिए {pack['suggested']} और मँगाएँ।"
                )
            elif kind == "out":
                tips.append(f"Check {pack['name']} · Out of stock. Check demand before reordering.")
                native.append(
                    f"{pack['name']} തീർന്നു. വീണ്ടും വാങ്ങും മുൻപ് ആവശ്യം നോക്കൂ."
                    if ml
                    else f"{pack['name']} खत्म है। मँगाने से पहले माँग जाँचें।"
                )
        elif kind == "slow":
            name = next(p["name"] for p in public["products"] if p["id"] == row["id"])
            native.append(
                f"{name} വിൽപ്പന കുറവാണ്. കൂടുതൽ വാങ്ങുന്നതിന് മുമ്പ് കാണാവുന്ന സ്ഥലത്തേക്ക് മാറ്റി നോക്കൂ."
                if ml
                else f"{name} की बिक्री धीमी है। और खरीदने से पहले इसे सामने रखकर देखें।"
            )
            tips.append(
                f"{row['title']} · {row['reason']} Try a more visible shelf before buying more."
            )
        else:
            tips.append(f"{row['title']} · {row['reason']}")
            name = next(r["name"] for r in public["requests"] if norm(r["name"]) == row["id"])
            native.append(
                f"കഴിഞ്ഞ 7 ദിവസത്തിൽ {row['qty']} തവണ {name} ചോദിച്ചു. കുറച്ച് വാങ്ങി നോക്കാം."
                if ml
                else f"पिछले 7 दिनों में {name} की {row['qty']} बार माँग हुई। थोड़ी मात्रा से शुरू करें।"
            )
    if not tips:
        tips.append("Record sales and requests for missing products to see suggestions here.")
        native.append(
            "വിൽപ്പനയും കിട്ടാതെ പോയ സാധനങ്ങളുടെ ആവശ്യവും രേഖപ്പെടുത്തൂ."
            if ml
            else "बिक्री और जो सामान नहीं मिला उसकी माँग दर्ज करें।"
        )
    plan = {"kind": "answer", "title": "Ways to improve sales", "lines": tips[:3], "tab": "stock"}
    if code in ("ml", "hi", "hinglish"):
        plan.update(
            original="\n".join([plan["title"], *tips[:3]]),
            title="വിൽപ്പന കൂട്ടാൻ" if ml else "बिक्री बढ़ाने के सुझाव",
            lines=native[:3],
        )
    return plan
