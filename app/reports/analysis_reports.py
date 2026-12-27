"""Build data-driven cards from a bounded, read-only report specification."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.shop.domain import available, check, day_after, line_value, product, rs

from .windows import LABEL, LABELS, bounds, comparison

METRICS = {
    "revenue": ("Sales", "₹"),
    "profit": ("Gross profit", "₹"),
    "margin": ("Gross margin", "%"),
    "average_bill": ("Average bill", "₹"),
    "bills": ("Completed bills", ""),
    "units": ("Units sold", ""),
    "units_total": ("Units sold", ""),
    "cash": ("Cash sales", "₹"),
    "upi": ("UPI sales", "₹"),
    "online": ("Online sales", "₹"),
    "credit_sales": ("Credit sales", "₹"),
    "collected": ("Old credit collected", "₹"),
}


def _measure(rows, metric, item):
    def total(name):
        return sum(row.get(name, 0) for row in rows)

    if not rows:
        return None
    if metric == "bills":
        return total("sales")
    if metric == "units_total":
        return sum(sum(row["units"].values()) for row in rows)
    if metric == "units":
        return sum(row["units"].get(item, 0) for row in rows)
    if metric in ("profit", "margin") and total("unknown"):
        return None
    if metric == "margin":
        if not total("revenue"):
            return None
        return int((Decimal(total("profit")) * 10000 / total("revenue")).quantize(1, ROUND_HALF_UP))
    if metric == "average_bill":
        if not total("sales"):
            return None
        return int((Decimal(total("revenue")) / total("sales")).quantize(1, ROUND_HALF_UP))
    if metric == "profit" and item:
        return sum(row["margins"].get(item, 0) for row in rows)
    return total("credit" if metric == "credit_sales" else metric)


def _format(value, unit):
    if value is None:
        return "No data"
    if unit == "₹":
        return rs(abs(value)) if value >= 0 else "−" + rs(-value)
    return f"{value / 100:g}%" if unit == "%" else str(value)


def _card(title, lines, pairs, unit, tab="today"):
    return {
        "kind": "answer",
        "title": title,
        "lines": lines,
        "tab": tab,
        "chart": {
            "unit": unit,
            "rows": [
                {"label": label, "value": value, "display": _format(value, unit)}
                for label, value in pairs
            ],
        },
    }


def _localized(card, title, lines):
    original = "\n".join([card["title"], *card["lines"]])
    return {**card, "title": title, "lines": lines, "original": original}


def _stock_value(shop, day, lang):
    rows = sorted(
        ((x["name"], line_value(x["price"], available(x, day))) for x in shop["products"].values()),
        key=lambda row: -row[1],
    )
    amount = rs(sum(n for _, n in rows))
    card = _card(
        "Stock at selling prices",
        [
            f"Available stock · {amount}",
            "Excludes expired and reserved units.",
        ],
        rows,
        "₹",
        "stock",
    )
    if lang == "ml":
        return _localized(
            card,
            "വിൽപ്പന വിലയിലെ സ്റ്റോക്ക് മൂല്യം",
            [f"ലഭ്യമായ സ്റ്റോക്ക് · {amount}", "കാലാവധി കഴിഞ്ഞതും മാറ്റിവച്ചതും ഉൾപ്പെടുത്തിയിട്ടില്ല."],
        )
    if lang in {"hi", "hinglish"}:
        return _localized(
            card,
            "बिक्री मूल्य पर स्टॉक",
            [f"उपलब्ध स्टॉक · {amount}", "एक्सपायर और आरक्षित सामान शामिल नहीं है।"],
        )
    return card


def _average_bill(card, lang, period, rows, span, current):
    ml = lang == "ml"
    when = LABELS[period][1 if ml else 2]
    amount = rs(current) if current is not None else ("കണക്കില്ല" if ml else "डेटा नहीं है")
    lines = [f"{when} · {amount}"]
    if len(rows) < span:
        lines.append(
            f"{span} ദിവസങ്ങളിൽ {len(rows)} ദിവസത്തെ കണക്കുണ്ട്."
            if ml
            else f"{span} में से {len(rows)} दिनों का रिकॉर्ड है।"
        )
    if current is None:
        lines.append("പൂർത്തിയായ ബില്ലുകൾ രേഖപ്പെടുത്തിയിട്ടില്ല." if ml else "कोई पूरा बिल दर्ज नहीं है।")
    else:
        count = sum(row["sales"] for row in rows)
        revenue = rs(sum(row["revenue"] for row in rows))
        lines.append(f"{count} ബില്ലുകളിൽ ആകെ {revenue}." if ml else f"{count} बिलों का कुल {revenue}।")
    return _localized(card, "ശരാശരി ബിൽ" if ml else "औसत बिल", lines)


def render(shop, spec, day, lang="en"):
    lang = lang.lower().split("-")[0]
    topic = spec["topic"]
    period = spec.get("period", "day")
    mode = spec.get("view", "auto")
    if topic == "stock_value":
        check(period == "day" and mode in ("auto", "breakdown"), "I can value current stock only.")
        return _stock_value(shop, day, lang)
    if topic == "today":
        topic = "revenue"
    if mode == "breakdown" and topic in {
        "items_sold",
        "top",
        "slow",
        "unsold",
        "inventory",
        "restock",
        "stock",
    }:
        mode = "auto"
    if (
        mode == "auto"
        and (period != "yesterday" or topic not in METRICS)
        and topic not in {"average_bill", "margin", "collected", "units_total"}
    ):
        return None
    check(topic in METRICS, "Try comparing sales, profit, bills or units sold.")
    check(period in LABEL, "Choose a supported report period.")
    if mode == "compare":
        end, prior, span = comparison(day, period)
    else:
        end, span = bounds(day, period)
    title, unit = METRICS[topic]
    item = spec.get("item")
    if item:
        check(topic in {"units", "profit"}, "Choose one product to check its units sold or profit.")
        pack = product(shop, item)
        title = f"{pack['name']} · {title.lower()}"
        item = pack["id"]
    check(topic != "units" or item, "Which product did you mean?")

    def window(last):
        dates = [day_after(last, i) for i in range(1 - span, 1)]
        rows = [shop["days"][dt] for dt in dates if dt in shop["days"]]
        return dates, rows, _measure(rows, topic, item)

    dates, rows, current = window(end)
    current_label = LABEL[period]
    if mode == "compare" and period not in ("day", "yesterday"):
        current_label = (
            f"{span} complete days"
            if period in {"week", "month"}
            else f"{current_label} · {span} complete days"
        )
    lines = [f"{current_label} · {_format(current, unit)}"]
    if mode == "compare":
        previous_dates, before, previous = window(prior)
        label = (
            "Yesterday"
            if period == "day"
            else f"Previous {span} days"
            if span > 1
            else "Day before"
        )
        points = [(label, previous), (current_label, current)]
        lines.append(f"{label} · {_format(previous, unit)}")
        if period not in ("day", "yesterday"):
            lines.extend(
                f"{name} · {window_dates[0]} to {window_dates[-1]}"
                for name, window_dates in ((current_label, dates), (label, previous_dates))
            )
        if len(before) == len(rows) == span and current is not None and previous is not None:
            diff = current - previous
            change = (
                "Unchanged"
                if not diff
                else ("Up " if diff > 0 else "Down ") + _format(abs(diff), unit)
            )
            lines.insert(0, change.replace("%", " percentage points"))
        else:
            lines.append("Incomplete records. Only recorded values are shown.")
    elif mode == "breakdown":
        check(topic == "revenue", "I can split sales by payment method or show units by product.")
        points = [
            (name, _measure(rows, k, None))
            for k, name in (
                ("cash", "Cash"),
                ("upi", "UPI"),
                ("online", "Online"),
                ("credit_sales", "Credit"),
            )
        ]
    else:
        points = (
            [
                (
                    date.fromisoformat(dt).strftime("%d %b"),
                    _measure([shop["days"][dt]], topic, item) if dt in shop["days"] else None,
                )
                for dt in dates
            ]
            if span > 1
            else []
        )
        if len(rows) < span:
            lines.append(f"Recorded days · {len(rows)} of {span}")
    if mode == "compare" and period == "day" and previous is not None and current is not None:
        lines.append("Today so far compared with all of yesterday.")
    if topic in {"profit", "margin"} and any(row["unknown"] for row in rows):
        lines.append("Some purchase costs are missing.")
    if topic == "average_bill":
        if current is None:
            lines.append("No completed bills recorded for this period.")
        else:
            lines.append(
                f"{rs(sum(row['revenue'] for row in rows))} across {sum(row['sales'] for row in rows)} completed bills."
            )
    if topic == "units_total":
        lines.append("Counts each product in its selling unit.")
    result = _card(title, lines, points, unit)
    if topic in {
        "average_bill",
        "margin",
        "units_total",
        "collected",
        "revenue",
        "units",
        "profit",
        "bills",
    }:
        result["context"] = {
            "kind": "sales" if topic == "revenue" else topic,
            "period": period,
            "view": mode,
        }
        if item:
            result["context"]["item"] = item
        result["period"] = period
    if topic == "average_bill" and mode == "auto" and lang in {"ml", "hi", "hinglish"}:
        return _average_bill(result, lang, period, rows, span, current)
    return result


def contribution(shop, spec, day):
    """Compare recorded gross profit for products sold, retaining ties."""
    period = spec.get("period", "day")
    check(spec.get("view", "auto") in {"auto", "breakdown"}, "Use one period to rank products.")
    end, span = bounds(day, period)
    start = day_after(end, 1 - span)
    days = [row for dt, row in shop["days"].items() if start <= dt <= end]
    check(
        not any(row["unknown"] for row in days),
        "Some purchase costs are missing. I can’t rank profit reliably.",
    )
    totals = {
        sku: sum(row["margins"].get(sku, 0) for row in days)
        for sku in shop["products"]
        if any(row["units"].get(sku) for row in days)
    }
    highest = spec["topic"] == "highest_profit"
    title = f"{LABEL[period]} · {'Highest' if highest else 'Lowest'} gross profit"
    context = {"kind": spec["topic"], "period": period}
    rows = []
    if totals:
        extreme = (max if highest else min)(totals.values())
        winners = [sku for sku, margin in totals.items() if margin == extreme]
        if len(winners) == 1:
            context["item"] = winners[0]
        rows = [(shop["products"][sku]["name"], extreme) for sku in winners]
    lines = [f"{name} · {_format(value, '₹')}" for name, value in rows]
    card = _card(title, lines or ["No sales recorded in this period."], rows, "₹")
    return {**card, "period": period, "context": context}
