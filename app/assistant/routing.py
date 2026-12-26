"""Resolve one turn using shop-local rules, follow-up context, then model interpretation."""

import logging
import re

from app.platform import activity
from app.reports import item_sales

from . import language, learning, questions, sarvam
from .schemas import Plan


def normalize(text):
    raw = " ".join(sarvam.digits(text).casefold().strip(" .?!।").split())
    return raw.replace("thirty days", "30 days").replace("seven days", "7 days")


def select(turn: Plan, text, public, db, shop_id, key, charge):
    if not turn.reconsider:
        if (
            key
            and not questions.has_credit_words(text)
            and (questions.complex_request(text) or language.is_question(turn.text))
        ):
            try:
                if recipe := learning.lookup(db, shop_id, text, key):
                    return recipe, "remembered"
            except Exception:
                logging.warning("Question memory lookup unavailable")
        if item_sales.wants_advice(text):
            return {"type": "query", "topic": "advice"}, "local"
        if turn.context and turn.context.kind != "credit":
            follow = item_sales.follow_up(text, turn.context) or language.product_followup(
                text, turn.context, public["products"]
            )
            if follow:
                return follow, "local"

    route = "local"

    def resolve(model):
        nonlocal route
        route = "model"
        activity.route(route)
        return model()

    action = language.interpret(
        turn.text,
        turn.inputLang or turn.lang,
        public["products"],
        public["accounts"],
        key,
        charge,
        report_resolver=resolve if key else None,
        force_report=turn.reconsider,
    )
    return action, route


def record_report(result, route, turn, text, action, db, shop_id, key):
    result["route"] = route
    activity.route(route)
    if route != "model" or re.search(
        r"\b(?:it|that|those|them|same|these)\b|^(?:and |what about |how about )", text
    ):
        return
    try:
        rule = learning.suggest(db, shop_id, text, key, action, turn.inputLang or turn.lang)
        if rule:
            result["suggestion"] = rule
    except Exception:
        logging.warning("Could not save a question suggestion")
