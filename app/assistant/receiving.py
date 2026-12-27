"""Parse stock arrivals separately from sales and absolute stock counts."""

import re
from datetime import date, timedelta

from app.shop.domain import line_value, money, quantity, rupees

from . import language as lang
from . import product_guide, questions

_ARRIVAL = re.compile(
    r"^(?:(?:today|so)[, ]+)?(?:(?:i|we)(?: have)? )?"
    r"(?:received|got|receive|restocked|stock in|delivered|took delivery of)\s+"
)
_ADD = re.compile(
    r"^(?:(?:can|could|would|will) (?:you|we) (?:please )?)?(?:please )?"
    r"(?:add|put|enter|record) (.+?) (?:in|into|to) (?:the |my |our )?(?:stock|inventory)$"
)
_END = re.compile(
    r" (?:has |have |just )?(?:arrived|came in|came|were delivered|was delivered)(?: today)?$"
)
_ADD_THEM = re.compile(r"\b(?:add|put) (?:it|them|this) (?:to|in) (?:the )?(?:stock|inventory)$")
_RETRY = "Give one delivery at a time, with the exact pack and the number received."
_UNITS = r"packets?|packs?|pkts?|pieces?|bottles?|loaves|loaf|boxes|box|units?|kg|tubs?"
_NEGATIVE = re.compile(
    r"\b(?:if|maybe|might|could have|already|never|don't|didn't|do not|not yet|"
    r"cancel|tomorrow we|expecting|expected|damaged|leaked|short|return(?:ed)?|reject\w*)\b"
    r"|मत |नहीं|വേണ്ട|ഇല്ല"
)


def _local_words(text):
    text = re.sub(r" (?:jod|jodh|add|daal) (?:do|dena)$", " jodo", text)
    text = re.sub(r" (?:जोड़|जोड|डाल) (?:दो|दीजिए)$", " जोड़ें", text)
    text = lang.normalize(text)
    text, stock_command = re.subn(
        r"(?:[, .]+)(?:സ്റ്റോക്കിൽ ചേർക്കാമോ|സ്റ്റോക്കിൽ ചേർക്കൂ|"
        r"സ്റ്റോക്കിൽ ചേർക്കുക|स्टॉक में जोड़ें|स्टॉक में जोड़ो|stock (?:mein|me) jodo)$",
        "",
        text,
    )
    text = re.sub(r" (?:കൂടി )?(?:വന്നു|എത്തി)$| (?:और )?आए हैं$| (?:aur )?aaye hain$", " arrived", text)
    text = re.sub(r" (?:പാക്കറ്റ്|പാക്കറ്റുകൾ|पैकेट|पैक)(?= |$)", " packets", text)
    if stock_command:
        text = f"add {text.removesuffix(' arrived')} to stock"
    return re.sub(r" (?:के|ke) (?=\d)", " ", text)


_DISCARD = re.compile(
    r"(?:please )?(?:no(?:,? thanks)?|(?:cancel|discard) "
    r"(?:(?:the |this |that |my )?(?:delivery|receipt)|it|this|that)|"
    r"(?:don't|do not) (?:add|save|record)(?: it| this| that| them)?(?: to (?:the )?stock)?)"
    r"(?:,? please)?"
)


def cancelled(raw):
    return product_guide._CANCEL.fullmatch(raw) or _DISCARD.fullmatch(raw)


def _supplier(label, cat):
    name = label.removeprefix("supplier ").removesuffix(" today")
    if re.search(
        r"\b(?:last|yesterday|tomorrow|today|week|month|ago|from|on|unpaid|due|nothing|"
        r"per|at|pay|not|no|money|received|days?|monday|tuesday|wednesday|thursday|"
        r"friday|saturday|sunday|supplier|each|or|with|without|full|and)\b",
        name,
    ):
        raise lang._Unclear("Give one supplier name, then say how much you paid.")
    return cat.account(name, "supplier")


def _check_unit(cat, item, unit):
    if not unit:
        return
    p = next(p for p in cat.products if p["id"] == item)
    if unit in ("unit", "units") or unit == p["unit"]:
        return
    if not product_guide._UNIT.get(unit) or (
        product_guide._UNIT[unit] != product_guide._UNIT.get(p["unit"])
    ):
        raise lang._Unclear("Check the pack and unit for this delivery.")


def _details(body, cat, day):
    fields = {}
    body = re.sub(r"\bunpaid$", "paid nothing", body)
    formats = (
        ("due", r"(?:rest |balance )?due(?: on)? (.+)"),
        ("paid", rf"(?:i |we )?(?:paid|have paid) ({lang._MONEY}|nothing(?: yet)?|in full|fully)"),
        ("expiry", r"(?:expiry|expires?|expiring|best before)(?: on)? (.+)"),
        ("supplier", r"from ([^,₹.\d]+)"),
        ("cost", rf"(?:at|cost|@) *{lang._MONEY}(?: each| per ({_UNITS}))?"),
    )
    while True:
        for key, pattern in formats:
            match = re.search(rf"[, .]+{pattern}$", body)
            if not match:
                continue
            if key in fields or (key == "paid" and "full" in fields):
                raise lang._Unclear("Give just one value for each delivery detail.")
            value = match[1]
            if key == "supplier":
                fields[key] = _supplier(value, cat)
            elif key in {"due", "expiry"}:
                today = date.fromisoformat(day)
                weekdays = "monday tuesday wednesday thursday friday saturday sunday".split()
                if value in weekdays:
                    offset = (weekdays.index(value) - today.weekday()) % 7
                    fields[key] = (today + timedelta(days=offset)).isoformat()
                else:
                    fields[key] = lang._date(value)
            elif key == "paid" and value in {"in full", "fully"}:
                fields["full"] = True
            elif key == "paid" and value.startswith("nothing"):
                fields[key] = 0
            else:
                fields[key] = lang.parse_amount(match[2] if key == "paid" else value)
                if key == "cost":
                    fields["cost_unit"] = match[2]
            body = body[: match.start()]
            break
        else:
            return body, fields


class UnknownWording(lang._Unclear):
    pass


def _match(body, cat):
    body = re.sub(r"\bmore ", "", body)
    shelf = re.search(r"(?:^| )(?:(?:at|on|in) )?(?:shelf )?([a-z]-? ?\d+)(?= |$)", body)
    if shelf:
        body = " ".join((body[: shelf.start()] + " " + body[shelf.end() :]).split())
    body = re.sub(r" (?:packet|pack) (?:pack|packet)(?= |$)", " packet", body)
    if re.search(r"(?:^| )[-−]\s*\d|\d+\.\d+ |[₹,;&]|\b(?:and|or|aur|plus|for)\b", body):
        raise lang._Unclear(_RETRY)
    line = lang._line(body, cat)
    if not line and not re.search(r"(?<!\w)\d+(?!\w)", body):
        line = lang._line("1 " + body, cat)
        if line:
            line.pop("qty")
    if not line:
        raise UnknownWording("Which item arrived? Say the exact product, pack size and quantity.")
    if shelf:
        p = next(p for p in cat.products if p["id"] == line["item"])
        if shelf[1].replace(" ", "") != lang.normalize(p.get("shelf") or "").replace(" ", ""):
            raise lang._Unclear(
                "That shelf doesn’t match this product. Check the pack and shelf in Stock."
            )
    return line


def _parse(text, cat, day):
    raw = text.lower().strip(" .!?？؟।")
    body = _local_words(raw)
    if _ARRIVAL.match(body):
        if re.search(r"[?？؟]", text) or re.match(
            r"^(?:(?:today|so)[, ]+)?(?:i |we )?delivered ", body
        ):
            raise lang._Unclear(
                "Did stock arrive at your shop? Say “received” with the quantity and item."
            )
        if re.fullmatch(rf"(?:received|got) {lang._MONEY} from .+", body):
            return None
        if re.match(r"^(?:received|got) (?:a |an )?(?:payment|order|credit)\b", body):
            return None
        body = _ARRIVAL.sub("", body)
    elif match := _ADD.fullmatch(body):
        body = match[1]
    elif _END.search(body) and not re.match(r"^(?:what|when|which|has|have|did|how|who|is) ", body):
        if re.search(r"[?？؟]", text):
            raise lang._Unclear("Check History for past deliveries. Say “received” to add stock.")
        body = _END.sub("", body)
    elif _ADD_THEM.search(body):
        body = re.sub(
            r"[., ]+(?:(?:can|could|would|will) (?:you|we) )?(?:please )?(?:add|put) "
            r"(?:it|them|this) (?:to|in) (?:the )?(?:stock|inventory)$",
            "",
            body,
        )
        body = re.sub(r"^so[, ]+", "", body)
        body = re.sub(
            r" (?:has |have )?(?:more )?stock (?:has )?(?:came|come|arrived)(?: today)?$", "", body
        )
        body = re.sub(r" (?:has|have) (?=\d)", " ", body)
        body = _END.sub("", body)
    else:
        return None
    if _NEGATIVE.search(raw) or re.search(r"\b(?:not|or|instead|without|minus)\b", raw):
        raise lang._Unclear("Check the delivery first. How many sellable units actually arrived?")
    body, fields = _details(body, cat, day)
    try:
        line = _match(body.removesuffix(" today"), cat)
    except UnknownWording as exc:
        if fields:
            raise lang._Unclear(str(exc)) from exc
        raise
    _check_unit(cat, line["item"], fields.pop("cost_unit", None))
    return {"type": "receive", **line, **fields}


def _resume(raw, previous, cat):
    state = previous.copy()
    text = _local_words(raw)
    named = re.sub(
        r"^(?:actually[, ]+)?(?:make (?:that|it) |change (?:it|that) to |i meant )?", "", text
    )
    if re.match(r"^\d+ ", named) and not lang.is_question(raw):
        line = lang._line(named, cat)
        if line:
            if line["item"] != state["item"]:
                raise lang._Unclear(
                    "That’s a different item. Cancel this delivery or say what arrived."
                )
            return {**state, "qty": line["qty"]}
    correction = re.fullmatch(
        rf"(?:(?:actually|no|sorry)[, ]+)?(?:(?:it was|make (?:that|it)|change (?:it|that) to|"
        rf"i meant|quantity is) )?(\d+)(?: ({_UNITS}))?(?:,? not (\d+))?",
        text,
    )
    if correction and (
        "qty" not in state
        or correction[2]
        or re.search(r"actually|sorry|make|change|meant|not|it was|quantity", text)
    ):
        if correction[3] and int(correction[3]) != state.get("qty"):
            raise lang._Unclear("The previous quantity doesn’t match. Say the delivery again.")
        _check_unit(cat, state["item"], correction[2])
        state["qty"] = int(correction[1])
    elif re.fullmatch(r"(?:i |we )?(?:paid )?(?:in full|fully paid|paid in full|all paid)", text):
        state["full"] = True
        state.pop("paid", None)
    elif re.fullmatch(
        r"(?:i |we )?(?:paid )?(?:nothing(?: yet)?|unpaid|not paid(?: yet)?|on credit)", text
    ):
        state["paid"] = 0
        state.pop("full", None)
    elif m := re.fullmatch(rf"(?:i |we )?(?:paid )?{lang._MONEY}", text):
        if "supplier" not in state or ("paid" not in text and "paid" in state):
            raise lang._Unclear("Say “change it to 5 packets” to correct the quantity.")
        state["paid"] = lang.parse_amount(m[1])
        state.pop("full", None)
    elif m := re.fullmatch(r"(?:from |supplier (?:is )?)([^,₹.\d]+)", text):
        state["supplier"] = _supplier(m[1], cat)
    elif m := re.fullmatch(rf"(?:unit cost|cost|at) {lang._MONEY}(?: each)?", text):
        state["cost"] = lang.parse_amount(m[1])
    elif text in {"stock only", "just stock", "only stock"}:
        for key in ("supplier", "paid", "due", "full"):
            state.pop(key, None)
    elif (
        ("paid" in state or "full" in state)
        and not state.get("supplier")
        and any(a["name"].casefold() == text and a["kind"] == "supplier" for a in cat.accounts)
    ):
        state["supplier"] = cat.account(text, "supplier")
    else:
        return None
    return state


_ADD_VERB = r"(?:add|put|enter|record|include|log)\b"
_REQUEST = re.compile(
    r"(?:\b(?:can|could|would|will) (?:you|we) (?:please )?|\b(?:please|kindly) |(?<=[.,!]) )"
    + _ADD_VERB
)
_DELIVERY = re.compile(
    r"\b(?:receiv(?:ed|ing)|got|arriv(?:ed|al)|came|come|delivered|delivery|dropped off|"
    r"new stock|fresh stock|restocked)\b"
)
_CONFLICT = re.compile(
    r"\b(?:orders?|bills?|billing|basket|cart|customer|list|sell|sold|sales?|buy|from|"
    r"expiry|expires?|expiring|cancel\w*|fail\w*|refus\w*|declin\w*|outgoing|outbound|"
    r"unpaid|per|balance|total|count|instead|should|would have|could have|last|ago|next|"
    r"how|when|why|did|whether|enough|possible|new (?:item|product))\b|[@₹]"
)
_UNCONFIRMED = re.compile(
    r"n['’]t\b|\b(?:may|might|will|would|could|soon|later|pending|tomorrow|due|yet|"
    r"waiting|planned|scheduled|delayed|on (?:the|its) way|(?:i|we) (?:have )?(?:just )?"
    r"(?:delivered|dropped off))\b|^(?:(?:today|so)[, ]+)?delivered\b"
)


def refers_to_delivery(request):
    # Reuse the first clause's product only if the request has no other product description.
    remainder = re.sub(r"^.*?\b" + _ADD_VERB, "", request)
    return not re.sub(
        rf"\b(?:\d+|{_UNITS}|it|them|these|those|this|that|more|another|extra|additional|"
        r"like|of|to|into|in|the|my|our|stock|inventory|please|now|today)\b",
        "",
        remainder,
    ).strip()


def _delivery_request(text):
    raw = " ".join(text.lower().replace("’", "'").split())
    request = _REQUEST.search(raw)
    if not request:
        return None
    intro = raw[: request.start()].rstrip(" .,!").removesuffix(" and").rstrip(" ,")
    if not _DELIVERY.search(intro) or lang.is_question(intro):
        return None
    return intro, raw[request.start() :].strip()


def turn(text, products, accounts, day, previous=None, resolve=None):
    clauses = None if previous else _delivery_request(text)
    if (
        not previous
        and not clauses
        and not re.search(
            r"\b(?:receiv\w*|got|restocked|stock|inventory|delivered|arrived|came|aaye)\b|"
            r"വന്നു|എത്തി|സ്റ്റോക്കിൽ|स्टॉक|आए",
            text,
            re.I,
        )
    ):
        return None
    cat = lang.Catalog(products, accounts)
    if clauses:
        intro, request = clauses
        if _UNCONFIRMED.search(intro) or any(
            _NEGATIVE.search(part) or _CONFLICT.search(part) for part in clauses
        ):
            return questions.clarify("What arrived at this shop? Give one item and its quantity.")
        # Preserve the existing local path for "5 milk arrived. Add them to stock."
        if _ARRIVAL.match(intro) or not _ADD_THEM.search(request.rstrip(" .!?？؟।")):
            action = resolve(("receive",), clauses=clauses) if resolve else None
            return action or questions.clarify(_RETRY)
    try:
        if previous:
            update = _resume(text.lower().strip(" .!?？؟।"), previous, cat)
            if update:
                if previous.get("supplier") and update.get("supplier") != previous["supplier"]:
                    for field in ("paid", "full", "due"):
                        update.pop(field, None)
                if update.get("full"):
                    update.pop("due", None)
                return update
        parsed = _parse(text, cat, day)
        if not previous or not parsed:
            return parsed
        if parsed["item"] != previous["item"]:
            raise lang._Unclear("Finish or cancel the open delivery before receiving another item.")
        # A repeated delivery sentence can correct just one field of an open receipt.
        merged = previous.copy()
        if (
            previous.get("supplier")
            and "supplier" in parsed
            and parsed["supplier"] != previous["supplier"]
        ):
            for field in ("paid", "full", "due"):
                merged.pop(field, None)
        if "paid" in parsed:
            merged.pop("full", None)
        if parsed.get("full"):
            merged.pop("paid", None)
            merged.pop("due", None)
        return {**merged, **parsed}
    except UnknownWording as exc:
        if resolve and not previous:
            if action := resolve(("receive",)):
                return action
        return questions.clarify(str(exc))
    except lang._Unclear as exc:
        return questions.clarify(str(exc))


def prepare(action, products):
    """Return a prompt for missing terms or an executable receive action."""
    p = next((p for p in products if p["id"] == action.get("item")), None)
    if not p:
        return None
    if "_pack" in action:
        return "packSize"
    if "qty" not in action:
        return "qty"
    quantity(action["qty"], p["unit"])
    cost = action.get("cost", p.get("cost") if p.get("costKnown", True) else None)
    if ("supplier" in action or "paid" in action or "full" in action) and cost is None:
        return "cost"
    total = rupees(line_value(money(cost, True), action["qty"])) if cost is not None else None
    if action.get("full"):
        action["paid"] = total
        del action["full"]
    if "supplier" in action and "paid" not in action:
        return "payment"
    if "paid" in action and action["paid"] < total and "supplier" not in action:
        return "supplier"
    return None
