"""Validate a report selection and compute the answer from one authorized shop snapshot."""

from app.orders import reports as order_reports
from app.reports import analysis_reports, forecast, item_sales
from app.reports.answers import answer
from app.reports.windows import LABEL, PERIODS, bounds
from app.shop.domain import RuleError, day_after, view

from . import questions


def report_for(shop, action, day, lang):
    result = _render(shop, action, day, lang)
    period = action.get("period", "day")
    topic = action.get("topic")
    if topic in analysis_reports.METRICS or topic in {
        "top",
        "items_sold",
        "slow",
        "unsold",
        "highest_profit",
        "lowest_profit",
        "pickups",
        "today",
    }:
        if period != "day" and action.get("view") != "compare":
            end, span = bounds(day, period)
            start = day_after(end, 1 - span)
            recorded = sum(start <= key <= end for key in shop["days"])
            result["window"] = {
                "start": start,
                "end": end,
                "days": span,
                "recorded": recorded,
                "includesToday": end == day,
            }
    return result


def _render(shop, action, day, lang):
    topic = action.get("topic")
    if not isinstance(topic, str) or topic not in questions.TOPICS:
        raise RuleError("Choose a shop report.")
    period = action.get("period", "day")
    if period not in PERIODS or (topic != "forecast" and period not in LABEL):
        raise RuleError(questions.WINDOW)
    if topic in {"stock", "price", "out", "list", "credit", "advice", "help"} and period != "day":
        if period not in {"week", "month"}:
            raise RuleError("I can only show the current record for that question.")
        # The tab selector sends its range along with current-only menu items.
        action = {**action, "period": "day"}
    if topic in {"restock", "inventory", "expiry"} and period not in ("day", "week", "month"):
        raise RuleError(questions.WINDOW)
    if action.get("view", "auto") not in ("auto", "compare", "trend", "breakdown"):
        raise RuleError("Choose a report view.")
    if "horizon" in action and (
        topic not in {"restock", "inventory", "forecast"}
        or action.get("period", "day") != "day"
        or type(action["horizon"]) is not int
        or action["horizon"] != 1
    ):
        raise RuleError(questions.HORIZON)
    if action.get("item") and topic not in questions.PRODUCT:
        raise RuleError(questions.SCOPE)
    if topic == "forecast":
        return forecast.render(shop, action, day)
    if topic in {"highest_profit", "lowest_profit"}:
        return analysis_reports.contribution(shop, action, day)
    if topic in questions.ORDER_TOPICS:
        return order_reports.render(shop, action, day, lang)
    if derived := analysis_reports.render(shop, action, day, lang):
        return derived
    if topic == "units":
        return item_sales.units_answer(shop, action, day)
    if topic == "advice":
        return item_sales.advice(view(shop, day), lang)
    return answer(shop, action, day, lang)
