"""Summarize the current shop’s pickup orders for the owner."""

from collections import Counter

from app.reports.windows import LABELS, bounds
from app.shop.domain import check, day_after

from .metrics import EVENTS, counts_for, history_incomplete
from .questions import GUIDE, QUEUE

_LABELS = {
    **LABELS,
    "empty": (
        "No completed pickups in this period.",
        "ഈ കാലയളവിൽ പിക്കപ്പുകൾ പൂർത്തിയായിട്ടില്ല.",
        "इस अवधि में कोई पिकअप पूरा नहीं हुआ।",
    ),
    "order_placed": ("Orders received", "ലഭിച്ച ഓർഡറുകൾ", "मिले ऑर्डर"),
    "order_packed": ("Orders packed", "പാക്ക് ചെയ്ത ഓർഡറുകൾ", "पैक किए गए ऑर्डर"),
    "order_collected": ("Picked up", "കൈമാറിയ ഓർഡറുകൾ", "ग्राहक ले गए"),
    "order_queue": ("Open orders now", "നിലവിലെ ഓർഡറുകൾ", "अभी खुले ऑर्डर"),
    "requested": ("Awaiting acceptance", "സ്വീകരിക്കാനുള്ളവ", "स्वीकृति बाकी"),
    "accepted": ("Awaiting payment", "പണം ലഭിക്കാനുള്ളവ", "भुगतान बाकी"),
    "paid": ("To pack", "പാക്ക് ചെയ്യാനുള്ളവ", "पैक करना बाकी"),
    "packing": ("Being packed", "പാക്ക് ചെയ്യുന്നു", "पैक हो रहे हैं"),
    "ready": ("Ready for pickup", "കൈമാറാൻ തയ്യാർ", "ले जाने के लिए तैयार"),
    "delivery": (
        "Tinkili tracks shop pickups only. Home deliveries aren’t recorded.",
        "കടയിൽ നിന്ന് കൈമാറിയവ മാത്രമാണ് കണക്കിൽ. ഹോം ഡെലിവറി രേഖപ്പെടുത്തുന്നില്ല.",
        "सिर्फ़ दुकान से पिकअप दर्ज होता है। होम डिलीवरी का रिकॉर्ड नहीं है।",
    ),
    "partial": (
        "Some older records are incomplete. Only verified counts are shown.",
        "ചില പഴയ വിവരങ്ങൾ ലഭ്യമല്ല. ഉറപ്പുള്ള കണക്കുകൾ മാത്രം കാണിക്കുന്നു.",
        "कुछ पुराने रिकॉर्ड अधूरे हैं। सिर्फ़ पक्के आँकड़े दिखाए गए हैं।",
    ),
}


def render(shop, spec, day, lang):
    check("storeKey" in shop, "Pickup orders aren’t enabled for this shop.")
    check(spec.get("view", "auto") in {"auto", "breakdown"}, "Ask for one order period at a time.")
    check(not any(spec.get(k) for k in ("customer", "supplier", "scope")), GUIDE)
    topic = spec["topic"]
    period = spec.get("period", "day")
    queue = topic in QUEUE
    if queue:
        check(
            period == "day",
            "I can show open orders right now. Ask how many were packed or picked up for a past period.",
        )
        counts = Counter(o["status"] for o in shop["orders"].values())
        keys = ("requested", "accepted", "paid", "packing", "ready")
        focus = QUEUE[topic] or "order_queue"
        counts["order_queue"] = sum(counts[k] for k in keys)
        missing = set()
    else:
        end, span = bounds(day, period)
        counts = counts_for(shop, day_after(end, 1 - span), end, day)
        keys = tuple(EVENTS)
        missing = set(EVENTS) if history_incomplete(shop) else set()
        if counts["undated"]:
            missing.add("order_packed")
        focus = "order_collected" if topic == "order_delivery" else topic

    def content(index):
        def label(key):
            return _LABELS[key][index]

        title = label(focus) if queue else f"{label(period)} · {label(focus)}"
        lines = [label("delivery")] if topic == "order_delivery" else []
        if missing:
            lines.append(label("partial"))
        elif focus == "order_collected" and counts[focus] == 0:
            lines.append(label("empty"))
        return (title if focus in missing else f"{title} · {counts[focus]}"), lines

    index = {"ml": 1, "hi": 2, "hinglish": 2}.get(lang.split("-")[0], 0)
    title, lines = content(index)
    result = {
        "kind": "answer",
        "context": {"kind": topic, "period": period},
        "title": title,
        "lines": lines,
        "chart": {
            "unit": "",
            "rows": [
                {
                    "label": _LABELS[k][index],
                    "display": str(counts[k]) if k not in missing else "—",
                    "value": counts[k] if k not in missing else None,
                }
                for k in keys
            ],
        },
    }
    if index:
        original, details = content(0)
        result["original"] = "\n".join([original, *details])
    return result
