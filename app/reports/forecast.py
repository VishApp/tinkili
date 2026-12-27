"""Forecast sales in each product's selling unit, separately from a restock recommendation."""

from app.shop.domain import check, day_after, estimate, product

from .windows import forecast_window


def render(shop, action, day):
    check(action.get("view", "auto") in {"auto", "breakdown"}, "Choose one forecast period.")
    period = action.get("period", "day")
    lead, span = forecast_window(day, period, action.get("horizon"))
    item = action.get("item")
    packs = [product(shop, item)] if item else shop["products"].values()
    start, end = day_after(day, lead), day_after(day, lead + span - 1)
    rows, details = [], []
    for pack in packs:
        result = estimate(shop, pack, day, span, lead=lead)
        name = pack["name"]
        value = result.target
        display = "Insufficient history" if value is None else f"{value} {pack['unit']}"
        rows.append({"label": name, "value": value, "display": display})
        if value is None:
            details.append(f"{name} · {display}")
            continue
        detail = f"{name} · {display} projected from {result.days} full in-stock days"
        if result.checks:
            detail += f" · {result.method}, daily backtest error {result.error:g} (MAE)"
        details.append(detail)
    context = {"kind": "forecast", "period": period}
    if item:
        context["item"] = packs[0]["id"]
    if action.get("horizon"):
        context["horizon"] = action["horizon"]
    return {
        "kind": "answer",
        "title": f"Demand estimate · {span} {'day' if span == 1 else 'days'}",
        "lines": [f"{start} to {end} · Projected units, before subtracting stock.", *details[:39]],
        "period": period,
        "context": context,
        "chart": {"unit": "", "rows": rows},
        "tab": "stock",
    }
