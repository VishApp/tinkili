"""Validate a report selection and compute the answer from one authorized shop snapshot."""

from app.orders import reports as order_reports
from app.reports import analysis_reports, item_sales
from app.reports.answers import answer
from app.shop.domain import RuleError, view

from . import questions


def report_for(shop, action, day, lang):
    topic = action.get("topic")
    if not isinstance(topic, str) or topic not in questions.TOPICS:
        raise RuleError("Choose a shop report.")
    if action.get("period", "day") not in ("day", "week", "month", "yesterday"):
        raise RuleError(questions.WINDOW)
    if action.get("view", "auto") not in ("auto", "compare", "trend", "breakdown"):
        raise RuleError("Choose a report view.")
    if "horizon" in action and (
        topic not in {"restock", "inventory"}
        or action.get("period", "day") != "day"
        or type(action["horizon"]) is not int
        or action["horizon"] != 1
    ):
        raise RuleError(questions.HORIZON)
    if action.get("item") and topic not in questions.PRODUCT:
        raise RuleError(questions.SCOPE)
    if topic in questions.ORDER_TOPICS:
        return order_reports.render(shop, action, day, lang)
    if derived := analysis_reports.render(shop, action, day, lang):
        return derived
    if topic == "units":
        return item_sales.units_answer(shop, action, day)
    if topic == "advice":
        return item_sales.advice(view(shop, day), lang)
    return answer(shop, action, day, lang)
