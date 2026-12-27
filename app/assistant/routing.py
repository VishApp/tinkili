"""Resolve one turn using shop-local rules, follow-up context, then model interpretation."""

import logging
import re

from app.platform import activity
from app.reports import item_sales

from . import language, learning, patterns, questions, receiving, sarvam
from .schemas import Plan
from .words import remove_label


def normalize(text):
    raw = " ".join(sarvam.digits(text).casefold().strip(" .?!।").split())
    return raw.replace("thirty days", "30 days").replace("seven days", "7 days")


class CounterInterpreter:
    """One decision per turn, after local parsing and before a general model call."""

    def __init__(self, turn, products, state, user, key, charge):
        self.turn = turn
        self.products = products
        self.accounts = state["accounts"].values()
        self.rules = state.get("phrases", {})
        self.user = user
        self.key = key
        self.charge = charge
        self.route = None
        self.candidate = None

    def resolve(self, allowed=("receive", "sale", "buy"), *, clauses=None):
        turn = self.turn
        if turn.guide or turn.receipt or turn.reconsider:
            return None
        if any(
            remove_label(turn.text.casefold(), label.casefold())[1]
            for account in self.accounts
            for label in [account["name"], *account.get("aliases", [])]
        ):
            return None
        binding = patterns.bind(
            turn.text,
            self.products,
            self.user,
            self.key,
            turn.inputLang or turn.lang,
            "counter",
            clauses=clauses,
        )
        if not binding:
            return None
        intent = binding.recall(self.rules, allowed)
        if intent:
            self.route = "remembered"
        else:
            self.route = "model"
            intent = patterns.classify(turn.text, binding, allowed, self.key, self.charge)
            if not intent:
                return questions.clarify(
                    "I’m unsure what changed. Is this a delivery, sale or buy list entry?"
                )
            if not turn.draft or intent == "receive":
                self.candidate = binding.fingerprint
        return binding.action(intent)


_REPORT_START = re.compile(
    r"\b(?:(?:can|could|will|would) (?:you|we|i) (?:please )?)?"
    r"(?P<question>list|show|see|tell|give|check|what|which|how many|how much)\b"
)
_OTHER_OPERATION = re.compile(
    r"[@₹]|\b(?:add|put|enter|log|include|record|save|set|change|edit|correct|update|"
    r"remove|cancel|discard|undo|buy|purchase|sell|sold|sale|orders?|bills?|"
    r"pay|paid|payment|cost|price|cash|upi|credit|due|balance|supplier|expiry|expires)\b"
)


def _stock_report(raw, public, previous):
    # A description of a delivery can precede a question about the saved inventory.
    ask = _REPORT_START.search(raw)
    if ask:
        intro = raw[: ask.start()]
        if not previous and not receiving._DELIVERY.search(intro):
            return None
        if receiving._UNCONFIRMED.search(intro) or receiving._NEGATIVE.search(intro):
            return None
        request = raw[ask.start("question") :]
    elif previous and re.fullmatch(r"(?:current |available )?(?:stock|inventory)", raw):
        request = raw
    else:
        return None
    if _OTHER_OPERATION.search(raw):
        return None
    if re.fullmatch(r"(?:list|show) (?:me )?(?:all )?(?:items|products)", request) or re.fullmatch(
        r"how (?:many|much) .+ do (?:we|i) have(?: now| today)?", request
    ):
        request += " in stock"
    if not re.search(questions._STOCK, request):
        return None
    cat = language.Catalog(public["products"], public["accounts"])
    try:
        report = questions.local(request, cat, True, language._query_item)
    except language._Unclear as exc:
        return questions.clarify(str(exc))
    if report and (report.get("topic") == "stock" or report["type"] == "clarify"):
        return report
    return None


def command(turn, public, day, previous, resolve=None):
    """Resolve explicit operations before a question, remembered report or active bill."""
    raw = normalize(turn.text).replace("’", "'")
    if previous and receiving.cancelled(raw):
        if language.is_question(turn.text):
            return questions.clarify("The delivery is still open. Say “cancel” to discard it.")
        return {"type": "discard_receipt"}
    if re.search(r"\b(?:damaged|leaked|reject(?:ed)?|short delivery)\b", raw):
        return questions.clarify(
            "How many sellable units actually arrived? Enter only those in Receive stock. "
            "Damaged units aren’t tracked separately."
        )
    if re.search(
        r"\b(?:don'?t|do not|never|didn't|cannot|can't|shouldn't|not to|if|suppose|imagine|"
        r"maybe|might|already|avoid)\b.*\b(?:add|bill|sell|buy|receive|stock|arrive|"
        r"payment|paid|save|delivery|order|remove|change|set|create|record)\w*\b|"
        r"(?:जोड़ना मत|मत जोड़|ചേർക്കേണ്ട|ചേർക്കരുത്)",
        raw,
    ):
        return questions.clarify(
            "Nothing changed. Say what actually arrived or ask for current stock."
        )
    if re.search(
        r"\b(?:write off|return(?:s|ed)?|refund|discount|invoice|other branch|"
        r"other shop|another shop|delete all|net profit|cash drawer|electricity)\b",
        raw,
    ):
        return questions.clarify("I can’t apply that request. No records have changed.")
    if re.search(
        r"^(?:did|when|have|has|was|were|how many)\b.*\b(?:arrive|received?|come in|came in|arrived|delivered)\b",
        raw,
    ) and not re.search(r"\borders?\b", raw):
        return questions.clarify(
            "Check History for past deliveries. For current quantities, ask what’s in stock."
        )
    if report := _stock_report(raw, public, previous):
        return report
    receipt = receiving.turn(
        turn.text, public["products"], public["accounts"], day, previous, resolve
    )
    if receipt:
        return receipt
    if (
        previous
        and not language.is_question(turn.text)
        and not re.match(
            r"^(?:bill|sell|sold|sale|show|list|today|stock|price|sales|profit|who|open|orders)\b",
            raw,
        )
    ):
        return questions.clarify(
            "A delivery is open. Give the corrected quantity, or cancel it first."
        )
    if turn.guide:
        return None
    text = re.sub(r"^(?:(?:can|could|would|will) you )?(?:please |kindly )?", "", raw)
    if re.match(r"^(?:close|resolve|decline) .*\bcredit request\b", text):
        return questions.clarify("Open Credit and choose the exact pending request to close.")
    if re.match(r"^remind\b", text):
        return questions.clarify("I can show due dates in Credit. I can’t send a reminder.")
    if re.match(r"^collect\b", text):
        return questions.clarify("To record a payment, say who paid, the amount and how they paid.")
    if re.search(r"\b(?:purchase|buying|unit) cost (?:is|was|to)\b", text):
        return questions.clarify(
            "For a new delivery, say the product, quantity and cost per unit. "
            "For a catalogue correction, use Edit in Stock."
        )
    if re.match(r"^i need .+\b(?:stock|inventory)\b", text) and re.search(
        r"\d", language.normalize(text)
    ):
        return questions.clarify("Did stock arrive, or should I put this on the buy list?")
    if re.fullmatch(r"undo (?:the )?last sale", text) and (
        not public["history"] or not public["history"][0]["title"].startswith("Sale · ")
    ):
        return questions.clarify("The last change wasn’t a sale. Check History before undoing it.")
    if re.match(r"^(?:add |i need )", text) and not turn.draft:
        if re.fullmatch(r"(?:add|i need) .+", text) and not re.search(
            r"\b(?:to|for|from|price|cost|new|product|item|bill|cash|upi|credit|report|list)\b",
            text,
        ):
            try:
                cat = language.Catalog(public["products"], public["accounts"])
                if language._sale(re.sub(r"^i need ", "", language.normalize(text)), cat):
                    return questions.clarify(
                        "Is this for a bill, a delivery or the buy list? Say “bill”, “received” or “buy” with the items."
                    )
            except language._Unclear as exc:
                return questions.clarify(str(exc))
    if re.match(r"^(?:add|put|remove|buy|set|change|update|watch|sell|bill|record) ", text):
        try:
            cat = language.Catalog(public["products"], public["accounts"])
            wording = language.normalize(text)
            if re.search(r"\b(?:list|stock|inventory)\b", text):
                local = language._inventory(wording, cat)
                if (
                    not local
                    and resolve
                    and re.search(
                        r"\b(?:to|on) (?:(?:the|my|our) )?(?:buy|shopping|purchase) list$", text
                    )
                ):
                    local = resolve(("buy",))
                return local or questions.clarify(
                    "Did you receive stock, count the stock on hand, or want to add an item to your buy list?"
                )
            if re.match(r"^(?:sell|bill|set|update|change|watch) ", text) and text != raw:
                local = language._parse(wording, cat)
                if not local and resolve and text.startswith(("sell ", "bill ")):
                    local = resolve(("sale",))
                return local or questions.clarify("Check the item and quantity.")
        except language._Unclear as exc:
            return questions.clarify(str(exc))
    return None


def select(turn: Plan, text, public, db, shop_id, interpreter):
    key, charge = interpreter.key, interpreter.charge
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
        operation_resolver=interpreter.resolve,
    )
    return action, interpreter.route or route


def record_report(result, route, turn, text, action, db, shop_id, key):
    result["route"] = route
    activity.route(route)
    if turn.context or turn.history or turn.draft or result.get("kind") != "answer":
        return
    if route != "model" or re.search(
        r"\b(?:it|that|those|them|same|these)\b|^(?:and |what about |how about )", text
    ):
        return
    try:
        if not _corroborated(text, action):
            return
        rule = learning.suggest(db, shop_id, text, key, action, turn.inputLang or turn.lang)
        if rule:
            result["suggestion"] = rule
    except Exception:
        logging.warning("Could not save a question suggestion")


def _corroborated(text, action):
    """A model proposal alone never qualifies as a reusable, standalone selection."""
    if action.get("item") or action.get("scope") or action.get("horizon"):
        return False
    from app.reports.grounding import explicit_period

    raw = questions.clean(text)
    default = "week" if action["topic"] in {"top", "slow", "unsold", "highest_profit", "lowest_profit", "requests"} else "day"
    if (explicit_period(raw) or default) != action.get("period", "day"):
        return False
    metric = questions._metric(raw)
    if metric is None and re.search(r"\btypical\b", raw):
        metric = questions._metric(re.sub(r"\btypical\b", "average", raw))
    if metric:
        return metric == action["topic"] and action.get("view", "auto") == "auto"
    if questions.uncertain(raw, action):
        return False
    independent = questions.local(raw, language.Catalog([], []), True, language._query_item)
    return bool(
        independent
        and independent.get("type") == "query"
        and independent["topic"] == action["topic"]
        and independent.get("view", "auto") == action.get("view", "auto")
    )
