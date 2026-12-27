from datetime import date

from app.reports import balances
from app.shop.domain import (
    check,
    day_after,
    demand_by_pack,
    estimate,
    money,
    product,
    report,
    rs,
    rupees,
    view,
)

from .windows import LABEL, LABELS, bounds


def _sales_insight(s, r, period, topic):
    profit = topic == "profit"
    if period == "day":
        series = [
            {"label": label, "value": r[label.lower()]}
            for label in ("Cash", "UPI", "Online", "Credit")
        ]
    else:
        series = []
        for offset in range(
            (date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])).days + 1
        ):
            dt = day_after(r["start"], offset)
            record = s["days"].get(dt)
            value = None
            if record and not (profit and record["unknown"]):
                value = rupees(record["profit" if profit else "revenue"])
            series.append(
                {
                    "label": date.fromisoformat(dt).strftime("%d %b"),
                    "value": value,
                }
            )
    return {
        "kind": "sales",
        **({"metric": "profit"} if profit else {}),
        "period": period,
        "series": series,
        "revenue": r["revenue"],
        "profit": r["profit"],
        "profitKnown": r["profitKnown"],
    }


def _restock(s, products, day, span):
    rows = []
    for item in products:
        pack = s["products"][item["id"]]
        result = estimate(s, pack, day, span)
        count, sold, target = result.days, result.sold, result.target
        name = pack["name"]
        if target is not None:
            more = max(0, target - item["qty"])
            days = "day" if count == 1 else "days"
            detail = (
                f"{name} · {sold} sold in {count} full {days} · {target} projected, "
                f"{item['qty']} available · add {more} ({pack['unit']})"
            )
        else:
            more = None
            detail = f"{name} · no recorded full day in stock yet"
        rows.append(({"label": name, "value": more}, detail, result.quality()))
    rows.sort(key=lambda row: not row[0]["value"])
    series = [point for point, _, _ in rows]
    needed = sum(bool(point["value"]) for point in series)
    if not series:
        summary = "Add products and record sales before estimating demand."
    elif all(point["value"] is None for point in series):
        summary = "No estimate yet. Record a full day of in-stock sales first."
    elif span == 1 and needed:
        picks = ", ".join(
            f"{point['label']} × {point['value']}" for point in series[: min(needed, 3)]
        )
        summary = f"Buy {picks}" + (f" and {needed - 3} more items." if needed > 3 else ".")
    elif len(series) == 1 and needed:
        summary = f"{series[0]['label']} needs about {series[0]['value']} more. Buy in stages."
    elif needed:
        summary = f"Restock {needed} {'item' if needed == 1 else 'items'}. Buy in stages."
    else:
        summary = "No extra stock needed for items with recorded history."
    lines = [summary, "Based on full in-stock days recorded in the last 30 days, excluding today."]
    if needed:
        lines.append("Check expiry dates before each purchase.")
    lines.extend(detail for _, detail, _ in rows)
    return lines, {
        "kind": "restock",
        "days": span,
        "series": series,
        "quality": [quality for _, _, quality in rows],
    }


def _inventory(s, products, day, span):
    rows = []
    for x in products:
        result = estimate(s, s["products"][x["id"]], day, span)
        days, sold, target = result.days, result.sold, result.target
        rows.append(
            {
                "name": x["name"],
                "unit": x["unit"],
                "available": x["qty"],
                "buy": None if target is None else max(0, target - x["qty"]),
                "days": days,
                "sold": sold,
                "forecast": result.quality(),
            }
        )
    rows.sort(key=lambda row: (not row["buy"], row["available"] != 0))
    needed = [x for x in rows if x["buy"]]
    stocked = sum(x["available"] > 0 for x in rows)
    if not rows:
        return ["Add a product in Stock to start tracking it."], []
    summary = f"{stocked} of {len(rows)} products in stock."
    if len(rows) == 1:
        summary = f"{rows[0]['name']} · {rows[0]['available']} available."
    missing = sum(x["buy"] is None for x in rows)
    window = "the next day" if span == 1 else f"the next {span} days"
    if needed:
        picks = ", ".join(f"{x['name']} × {x['buy']}" for x in needed[:3])
        others = f" and {len(needed) - 3} more" if len(needed) > 3 else ""
        plan = f"For {window}, buy {picks}{others}."
    elif missing == len(rows):
        plan = "Record a full day of in-stock sales before estimating demand."
    else:
        plan = f"Enough for {window} on items with recorded sales history."
    lines = [summary, plan]
    if len(rows) > 1:
        lowest = {}
        for row in rows:
            unit = row["unit"]
            if unit not in lowest or row["available"] < lowest[unit]["available"]:
                lowest[unit] = row
        lines.append(
            "Lowest counts by unit · "
            + ", ".join(
                f"{row['name']} ({row['available']} {row['unit']})"
                for row in list(lowest.values())[:5]
            )
        )
    if 0 < missing < len(rows):
        lines.append(f"No full day of sales history for {missing} of these products.")
    return lines, rows


def _sales_brief(r, period, lang):
    n = r["sales"]
    title, sales, gross, partial, cash, online, credit, collected = {
        "en": (
            LABEL[period] + f" · {n} " + ("bill" if n == 1 else "bills"),
            "Sales",
            "Gross profit",
            "known costs only",
            "Cash",
            "Online",
            "Credit",
            "Old credit collected",
        ),
        "hi": (
            LABELS[period][2] + f" · {n} बिल",
            "बिक्री",
            "सकल मुनाफ़ा",
            "सिर्फ़ दर्ज लागत के आधार पर",
            "नकद",
            "ऑनलाइन",
            "उधार",
            "पुराने उधार की वसूली",
        ),
        "ml": (
            LABELS[period][1] + f" · {n} ബിൽ",
            "വിൽപ്പന",
            "മൊത്ത ലാഭം",
            "രേഖപ്പെടുത്തിയ ചെലവുകൾ മാത്രം",
            "പണം",
            "ഓൺലൈൻ",
            "കടം",
            "പഴയ കടത്തിൽ നിന്ന് ലഭിച്ചത്",
        ),
    }[lang]
    if r["profit"] < 0:
        gross = {"en": "Gross loss", "hi": "सकल घाटा", "ml": "മൊത്ത നഷ്ടം"}[lang]
    methods = [f"{cash} ₹{r['cash']}", f"UPI ₹{r['upi']}"]
    if r["online"]:
        methods.append(f"{online} ₹{r['online']}")
    methods.append(f"{credit} ₹{r['credit']}")
    return title, [
        f"{sales} · ₹{r['revenue']}",
        f"{gross} · ₹{abs(r['profit'])}" + ("" if r["profitKnown"] else f" ({partial})"),
        " · ".join(methods),
        f"{collected} · ₹{r['collected']}",
    ]


def answer(s, a, day, lang="en"):
    v = view(s, day)
    period = a.get("period", "day")
    check(period in LABEL, "Choose a supported report period.")
    r = v["reports"].get(period) or report(s, day, period)
    t = a.get("topic", "help")
    check(isinstance(t, str), "Choose a shop question.")
    p = product(s, a["item"]) if a.get("item") else None
    products = [x for x in v["products"] if not p or p["id"] == x["id"]]
    tab = "stock"
    label = LABEL[period]
    extra = {}
    if t in (
        "inventory",
        "restock",
        "stock",
        "items_sold",
        "top",
        "slow",
        "unsold",
        "out",
        "profit",
        "bills",
    ):
        extra["context"] = {"kind": t, "period": period, **({"item": p["id"]} if p else {})}
    span = a.get("horizon", {"day": 2, "week": 7, "month": 30}.get(period))
    if span == 1:
        extra["context"]["horizon"] = span
    if t == "inventory":
        title = "Stock & restock"
        lines, extra["stockRows"] = _inventory(s, products, day, span)
    elif t == "out":
        title = "Out of stock"
        lines = [f"{x['name']} · 0 available" for x in products if not x["qty"]]
        if products and not lines:
            lines = ["All listed products have stock available."]
    elif t in ("stock", "price"):
        title = "Available stock" if t == "stock" else "Selling prices"
        lines = [
            f"{x['name']} · {x['qty']} available · {rs(money(x['price']))}/{x['unit']}"
            + (f" · {x['shelf']}" if x["shelf"] else "")
            for x in products
        ]
    elif t == "expiry":
        title = "Expiry by batch"
        start, end = None, None
        if "period" in a:
            start = day
            end = day_after(day, {"day": 0, "week": 6, "month": 29}[period])
            title += f" · {day}" if day == end else f" · {day} to {end}"
        lines = [
            f"{b['expiry']} · {x['name']} × {b['qty']}"
            + (" · expired" if b["expiry"] < day else "")
            for x in products
            for b in x["batches"]
            if b["expiry"] and b["qty"] and (not start or start <= b["expiry"] <= end)
        ]
        lines.sort()
        if not lines:
            lines = [
                "No recorded batch expiry in this period." if start else "No expiry dates recorded."
            ]
    elif t == "restock" and span != 2:
        title = f"{span}-day restock estimate"
        lines, extra["insight"] = _restock(s, products, day, span)
    elif t == "restock":
        title = "Buy for the next two days"
        summary, extra["stockRows"] = _inventory(s, products, day, span)
        lines = [
            f"{x['name']} × {x['suggested']} · {x['reason']}"
            for x in products
            if x["suggested"] or p
        ]
        if not lines:
            lines = summary[1:] or ["Add a product in Stock first."]
    elif t == "list":
        title = "Buying list"
        lines = [
            f"{x['name']} × {x['qty']}" + (" · watching" if x["watch"] else "") for x in v["buy"]
        ]
    elif t == "pickups":
        title, tab = label + " · pickup sales", "requests"
        bills = "bill" if r["pickups"] == 1 else "bills"
        lines = [f"{r['pickups']} linked {bills} · ₹{r['pickupRevenue']} included in sales"]
        by_id = {x["id"]: x for x in products}
        for request in v["requests"]:
            item = by_id.get(request["item"])
            if item and item["qty"]:
                status = "Shared" if request["sharedOn"] else "Ready to share"
                lines.append(f"{status} · {item['name']} · ₹{item['price']} each")
        if len(lines) == 1:
            lines.append("No recently requested packs in stock to share.")
    elif t == "requests":
        period = a.get("period", "week")
        end, span = bounds(day, period)
        title, tab = (
            "Unfilled requests · "
            + (f"{span} days" if period in ("week", "month") else LABEL[period]),
            "requests",
        )
        requests = v["requests"] if period == "week" else demand_by_pack(s, end, span)
        lines = [
            f"{x['name']} · {x['count']} " + ("request" if x["count"] == 1 else "requests")
            for x in requests
            if x["count"]
        ]
    elif t == "credit":
        return balances.report(s, a, lang)
    elif t in ("top", "slow", "items_sold", "unsold"):
        labels = {
            "top": "top sellers",
            "slow": "slow sellers",
            "items_sold": "items sold",
            "unsold": "no sales",
        }
        title, tab = f"{label} · {labels[t]}", "today"
        ranked = r["slow" if t == "slow" else "top"]
        if t == "unsold":
            sold = {x["name"] for x in ranked}
            lines = [
                f"{x['name']} · {x['qty']} available" for x in products if x["name"] not in sold
            ]
            if products and not lines:
                lines = ["Every listed product has a recorded sale in this period."]
        else:
            lines = [f"{x['name']} · {x['qty']} sold" for x in ranked]
            if not lines and t != "slow":
                lines = ["No completed sales recorded for this period."]
    elif t == "bills":
        title, tab = f"{label} · {r['sales']} " + ("bill" if r["sales"] == 1 else "bills"), "today"
        lines = [f"Completed pickups · {r['pickups']}", f"Sales · ₹{r['revenue']}"]
    elif t in ("cash", "upi", "online", "credit_sales"):
        method = {"cash": "Cash", "upi": "UPI", "online": "Online", "credit_sales": "Credit"}[t]
        title, tab = f"{label} · {method} sales", "today"
        lines = [f"{method} · ₹{r[method.lower()]}", f"Total sales · ₹{r['revenue']}"]
        if t == "credit_sales" and lang.split("-")[0] in ("ml", "hi", "hinglish"):
            extra["original"] = "\n".join([title, *lines])
            ml = lang.startswith("ml")
            when = LABELS[period][1 if ml else 2]
            title = when + (" · കടമായി വിറ്റത്" if ml else " · उधार बिक्री")
            lines = [
                ("കടം" if ml else "उधार") + f" · ₹{r['credit']}",
                ("ആകെ വിൽപ്പന" if ml else "कुल बिक्री") + f" · ₹{r['revenue']}",
            ]
    elif t == "profit" and p:
        title, tab = f"{label} · {p['name']}", "today"
        row = next((x for x in r["top"] if x["name"] == p["name"]), None)
        if not row:
            lines = ["No completed sales of this product in this period."]
        else:
            lines = [f"Gross profit · ₹{row['profit']}", f"{row['qty']} sold"]
            if not r["profitKnown"]:
                lines.append("Only known costs included. Some sales are missing costs.")
    elif t in ("profit", "revenue", "today"):
        tab = "today"
        if t != "profit" or period != "day":
            extra["insight"] = _sales_insight(s, r, period, t)
        title, lines = _sales_brief(r, period, "en")
        if t == "profit":
            title = label + " · gross " + ("loss" if r["profit"] < 0 else "profit")
            lines = [lines[1], lines[0]]
        code = lang.lower().replace("_", "-").split("-")[0]
        if code == "hinglish":
            code = "hi"
        if code in {"hi", "ml"} and t != "profit":
            extra["original"] = "\n".join([title, *lines])
            title, lines = _sales_brief(r, period, code)
        if t == "profit" and r["profitKnown"] and r["top"]:
            lines += [
                f"{x['name']} · ₹{x['profit']} profit"
                for x in sorted(r["top"], key=lambda i: -i["profit"])[:5]
            ]
    else:
        title, tab = "Try a shop command", "bill"
        lines = [
            "Say the quantities and product names to start a bill.",
            "Who owes me money?",
            "What should I restock?",
            "Show this week’s profit",
        ]
    return dict(
        kind="answer",
        title=title,
        lines=lines[:40] or ["No matching records yet."],
        tab=tab,
        period=period,
        **extra,
    )
