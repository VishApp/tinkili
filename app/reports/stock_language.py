"""Render stock answers from the same shop snapshot without a translation request."""

from app.assistant.lexicon import LABELS
from app.reports import analysis_reports, item_sales
from app.reports.windows import LABELS as WINDOW_LABELS
from app.reports.windows import bounds, comparison
from app.shop.domain import available, day_after, forecast, product, rs
from app.shop.locations import product_labels

_UNITS = {
    "pack": ("പാക്കറ്റ്", "पैकेट"),
    "packet": ("പാക്കറ്റ്", "पैकेट"),
    "piece": ("എണ്ണം", "पीस"),
    "loaf": ("ലോഫ്", "लोफ़"),
    "bottle": ("കുപ്പി", "बोतल"),
    "box": ("പെട്ടി", "डिब्बा"),
    "kg": ("കിലോ", "किलो"),
    "litre": ("ലിറ്റർ", "लीटर"),
    "dozen": ("ഡസൻ", "दर्जन"),
}


def _name(pack, ml):
    # A UI translation is not proof of product identity. Only use a label published
    # for this SKU by this catalogue and keep merchant brand names unchanged.
    name = pack["name"]
    terms = product_labels(pack)
    if terms and name in LABELS["en"]:
        local = LABELS["ml" if ml else "hi"][LABELS["en"].index(name)]
        if local in terms:
            return local
    return name


def format_amount(n, unit, ml):
    return f"{n} {_UNITS.get(unit, (unit, unit))[0 if ml else 1]}"


def _stock(packs, day, ml, out):
    title = "ലഭ്യമായ സ്റ്റോക്ക്" if ml else "उपलब्ध स्टॉक"
    if out:
        title = "സ്റ്റോക്ക് തീർന്നവ" if ml else "खत्म हो चुका स्टॉक"
    lines = []
    for pack in packs:
        qty = available(pack, day)
        if out and qty:
            continue
        name = _name(pack, ml)
        amount = format_amount(qty, pack["unit"], ml)
        if out:
            lines.append(f"{name} · {amount}")
            continue
        price = rs(pack["price"])
        shelf = " · " + pack["shelf"] if pack.get("shelf") else ""
        lines.append(
            f"{name} · {amount} ലഭ്യമാണ് · ഒന്നിന് {price}{shelf}"
            if ml
            else f"{name} · {amount} उपलब्ध · प्रति इकाई {price}{shelf}"
        )
    if not lines:
        lines = ["എല്ലാ സാധനങ്ങളും സ്റ്റോക്കിലുണ്ട്." if ml else "सभी सामान स्टॉक में हैं।"]
    return title, lines[:40]


def _stock_readout(title, packs, day, code):
    ml = code == "ml"
    lines = [title]
    stocked = 0
    for pack in packs:
        qty = available(pack, day)
        stocked += qty > 0
        if code == "en":
            lines.append(f"{pack['name']}, {item_sales._amount(pack['unit'], qty)}")
        else:
            lines.append(f"{_name(pack, ml)}, {format_amount(qty, pack['unit'], ml)}")
    text = ". ".join(lines) + "."
    if len(text) <= 320:
        return text
    if code == "en":
        return f"{stocked} of {len(packs)} products in stock. Ask about an item for its quantity."
    if ml:
        return f"{len(packs)} ഇനങ്ങളിൽ {stocked} എണ്ണം സ്റ്റോക്കിലുണ്ട്. അളവ് അറിയാൻ സാധനത്തിന്റെ പേര് പറയൂ."
    return f"{len(packs)} में से {stocked} सामान स्टॉक में हैं। मात्रा जानने के लिए सामान का नाम बताएं।"


def _inventory(rows, span, ml, shop):
    names = {p["name"]: _name(p, ml) for p in shop["products"].values()}
    title = "സ്റ്റോക്കും വാങ്ങേണ്ട സാധനങ്ങളും" if ml else "स्टॉक और खरीदारी"
    stocked = sum(r["available"] > 0 for r in rows)
    if len(rows) == 1:
        row = rows[0]
        name = names[row["name"]]
        amount = format_amount(row["available"], row["unit"], ml)
        summary = f"{name} · {amount} ലഭ്യമാണ്." if ml else f"{name} · {amount} उपलब्ध हैं।"
    else:
        summary = (
            f"{len(rows)} ഇനങ്ങളിൽ {stocked} എണ്ണം സ്റ്റോക്കിലുണ്ട്."
            if ml
            else f"{len(rows)} में से {stocked} सामान स्टॉक में हैं।"
        )
    needed = [r for r in rows if r["buy"]]
    if needed:
        picks = ", ".join(
            f"{names[r['name']]} {format_amount(r['buy'], r['unit'], ml)}" for r in needed[:3]
        )
        extra = len(needed) - 3
        if extra > 0:
            picks += f", കൂടാതെ {extra} ഇനങ്ങൾ" if ml else f" और {extra} अन्य सामान"
        plan = (
            f"അടുത്ത {span} ദിവസത്തേക്ക് {picks} വാങ്ങാം." if ml else f"अगले {span} दिनों के लिए {picks} मंगाएँ।"
        )
    elif all(r["buy"] is None for r in rows):
        plan = _no_history(ml)
    else:
        plan = (
            f"കണക്കുള്ള ഇനങ്ങൾക്ക് അടുത്ത {span} ദിവസത്തേക്ക് സ്റ്റോക്ക് മതിയാകും."
            if ml
            else f"जिन सामानों का रिकॉर्ड है, उनका स्टॉक अगले {span} दिनों के लिए काफ़ी है।"
        )
    lines = [summary, plan]
    missing = sum(r["buy"] is None for r in rows)
    if 0 < missing < len(rows):
        lines.append(
            f"{missing} ഇനങ്ങൾക്ക് ഒരു മുഴുവൻ ദിവസത്തെ കണക്കില്ല."
            if ml
            else f"{missing} सामानों के लिए पूरे दिन का रिकॉर्ड नहीं है।"
        )
    return title, lines


def _no_history(ml):
    return (
        "ആവശ്യം കണക്കാക്കാൻ സാധനം സ്റ്റോക്കിലുണ്ടായിരുന്ന ഒരു മുഴുവൻ ദിവസത്തെ വിൽപ്പന രേഖപ്പെടുത്തണം."
        if ml
        else "अनुमान के लिए स्टॉक उपलब्ध रहने वाले एक पूरे दिन की बिक्री दर्ज करें।"
    )


def _restock(shop, packs, day, span, ml):
    title = f"അടുത്ത {span} ദിവസത്തേക്കുള്ള വാങ്ങൽ" if ml else f"अगले {span} दिनों की खरीदारी"
    details = []
    missing = []
    for pack in packs:
        days, sold, target = forecast(shop, pack, day, span)
        name = _name(pack, ml)
        if target is None:
            missing.append(name)
            continue
        have = available(pack, day)
        buy = max(0, target - have)
        quantity = format_amount(buy, pack["unit"], ml)
        detail = (
            (
                f"{name} · {quantity} കൂടി വാങ്ങാം. {days} ദിവസത്തിൽ {sold} വിറ്റു. ആവശ്യം ഏകദേശം {target}, ബാക്കി {have}."
                if ml
                else f"{name} · {quantity} और मंगाएँ। {days} दिनों में {sold} बिके। अनुमानित ज़रूरत {target}, उपलब्ध {have}।"
            )
            if buy
            else (
                f"{name} · ഇപ്പോൾ വാങ്ങേണ്ടതില്ല. ആവശ്യം ഏകദേശം {target}, ബാക്കി {have}."
                if ml
                else f"{name} · अभी खरीदने की ज़रूरत नहीं है। अनुमानित ज़रूरत {target}, उपलब्ध {have}।"
            )
        )
        details.append((buy, detail))
    if not details:
        return title, [_no_history(ml)]
    details.sort(key=lambda row: not row[0])
    lines = [line for buy, line in details if buy or span > 2 or len(packs) == 1]
    if not lines:
        lines.append(
            "കണക്കുള്ള ഇനങ്ങൾക്ക് ഇപ്പോഴത്തെ സ്റ്റോക്ക് മതിയാകും."
            if ml
            else "जिन सामानों का रिकॉर्ड है, उनका स्टॉक काफ़ी है।"
        )
    if span > 2:
        needed = sum(bool(buy) for buy, _ in details)
        if needed:
            lines.insert(
                0,
                f"വാങ്ങേണ്ട ഇനങ്ങൾ {needed}. കാലാവധി നോക്കി ഘട്ടം ഘട്ടമായി വാങ്ങാം."
                if ml
                else f"{needed} चीज़ों की ज़रूरत है। एक्सपायरी देखकर थोड़ी-थोड़ी मात्रा में मंगाएँ।",
            )
        lines.append(
            "ഇന്നൊഴികെ കഴിഞ്ഞ 30 ദിവസങ്ങളിൽ മുഴുവൻ സമയവും സ്റ്റോക്കുണ്ടായിരുന്ന ദിവസങ്ങളുടെ കണക്കാണിത്."
            if ml
            else "यह अनुमान आज से पहले के 30 दिनों में पूरे दिन उपलब्ध स्टॉक की बिक्री पर आधारित है।"
        )
    if missing:
        names = ", ".join(missing[:3])
        lines.append(
            (
                f"{len(missing)} ഇനങ്ങൾക്ക് കണക്കില്ല · {names}"
                if ml
                else f"{len(missing)} सामानों के लिए पूरा रिकॉर्ड नहीं है · {names}"
            )
        )
    return title, lines[:40]


def _units(plan, shop, action, day, ml):
    period = action.get("period", "day")
    when = WINDOW_LABELS[period][1 if ml else 2]
    if plan.get("insight", {}).get("kind") == "units":
        insight = plan["insight"]
        amount = format_amount(insight["sold"], insight["unit"], ml)
        name = _name(shop["products"][insight["item"]], ml)
        title = f"{name} · {amount} വിറ്റു" if ml else f"{name} की बिक्री · {amount}"
        return title, [
            f"{when} · സ്ഥിരീകരിച്ച വിൽപ്പനയും കൈമാറിയ ഓർഡറുകളും മാത്രം."
            if ml
            else f"{when} · सिर्फ़ पक्की बिक्री और ग्राहक को दिए गए ऑर्डर।"
        ]

    pack = product(shop, action["item"]) if action.get("item") else None
    title = "വിറ്റ എണ്ണം" if ml else "बिकी हुई इकाइयाँ"
    if pack:
        title = _name(pack, ml) + " · " + title
    if action.get("view") == "compare":
        end, prior, span = comparison(day, period)
    else:
        end, span = bounds(day, period)

    def window(last):
        dates = [day_after(last, -i) for i in range(span)]
        rows = [shop["days"][dt] for dt in dates if dt in shop["days"]]
        value = analysis_reports._measure(rows, action["topic"], pack["id"] if pack else None)
        if value is None:
            return ("കണക്കില്ല" if ml else "रिकॉर्ड नहीं है"), len(rows)
        return (format_amount(value, pack["unit"], ml) if pack else str(value)), len(rows)

    current, days = window(end)
    lines = [f"{when} · {current}"]
    if action.get("view") == "compare":
        previous, before = window(prior)
        label = f"അതിന് മുമ്പത്തെ {span} ദിവസം" if ml else f"उससे पहले के {span} दिन"
        if period == "day":
            label = "ഇന്നലെ" if ml else "कल"
        lines.append(f"{label} · {previous}")
        if period not in ("day", "yesterday"):
            lines.extend(f"{day_after(dt, 1 - span)} – {dt}" for dt in (end, prior))
        if days != span or before != span:
            lines.append("ഭാഗിക കണക്കുകൾ മാത്രം." if ml else "रिकॉर्ड अधूरा है।")
        else:
            values = plan["chart"]["rows"]
            change = values[1]["value"] - values[0]["value"]
            if change:
                direction = (
                    ("കൂടി" if change > 0 else "കുറഞ്ഞു") if ml else ("ज़्यादा" if change > 0 else "कम")
                )
                lines.append(f"{abs(change)} {direction}.")
            else:
                lines.append("മാറ്റമില്ല." if ml else "कोई बदलाव नहीं।")
            if period == "day":
                lines.append("ഇന്ന് ഇതുവരെ, ഇന്നലെ മുഴുവൻ." if ml else "आज अब तक और कल का पूरा दिन।")
    elif days < span and span > 1:
        lines.append(
            f"{span} ദിവസങ്ങളിൽ {days} ദിവസത്തെ കണക്കുണ്ട്."
            if ml
            else f"{span} में से {days} दिनों का रिकॉर्ड है।"
        )
    if not pack:
        lines.append(
            "ഓരോ സാധനവും അതിന്റെ വിൽപ്പന യൂണിറ്റിലാണ് എണ്ണിയത്."
            if ml
            else "हर सामान को उसकी बिक्री की इकाई में गिना गया है।"
        )
    return title, lines


def localize(plan, lang, shop, action, day):
    code = lang.lower().replace("_", "-").split("-")[0]
    topic = action.get("topic")
    if plan.get("kind") != "answer" or "original" in plan:
        return plan
    full_stock = topic == "stock" and not action.get("item") and len(shop["products"]) > 2
    if full_stock and code == "en":
        readout = _stock_readout(plan["title"], shop["products"].values(), day, code)
        return {**plan, "readout": readout}
    if code not in {"ml", "hi", "hinglish"} or topic not in {
        "stock",
        "out",
        "inventory",
        "restock",
        "units",
        "units_total",
    }:
        return plan
    ml = code == "ml"
    span = action.get(
        "horizon", {"day": 2, "week": 7, "month": 30}.get(action.get("period", "day"))
    )
    if topic in {"units", "units_total"}:
        title, lines = _units(plan, shop, action, day, ml)
    elif not shop["products"]:
        title = "സ്റ്റോക്ക്" if ml else "स्टॉक"
        lines = ["ആദ്യം സ്റ്റോക്കിൽ ഒരു സാധനം ചേർക്കൂ." if ml else "पहले स्टॉक में सामान जोड़ें।"]
    elif topic == "inventory":
        title, lines = _inventory(plan["stockRows"], span, ml, shop)
    else:
        packs = (
            [product(shop, action["item"])]
            if action.get("item")
            else list(shop["products"].values())
        )
        if topic == "restock":
            title, lines = _restock(shop, packs, day, span, ml)
        else:
            title, lines = _stock(packs, day, ml, topic == "out")
    original = "\n".join([plan["title"], *plan["lines"]])
    result = {**plan, "title": title, "lines": lines, "original": original}
    if full_stock:
        result["readout"] = _stock_readout(title, shop["products"].values(), day, code)
        return result
    # Long brand names can exceed the speech ticket limit even with just two rows.
    if len(". ".join([title, *lines[:2]])) > 310:
        summary = lines[0]
        if topic == "inventory":
            needed = sum(bool(row["buy"]) for row in plan["stockRows"])
            if needed:
                summary += (
                    f" അടുത്ത {span} ദിവസത്തേക്ക് {needed} ഇനങ്ങൾ വാങ്ങാം. പട്ടിക സ്ക്രീനിലുണ്ട്."
                    if ml
                    else f" अगले {span} दिनों के लिए {needed} चीज़ें मंगाएँ। सूची स्क्रीन पर है।"
                )
        result["readout"] = f"{title}. {summary}"
    return result
