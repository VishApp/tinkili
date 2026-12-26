"""Bind model proposals to the authorized catalogue, dates, quantities and pending review."""

import re
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from app.shop.domain import count

from . import (
    language,
    learning,
    patterns,
    planner,
    product_guide,
    questions,
    receiving,
    retrieval,
    sarvam,
)
from .words import remove_label

_DAYS = re.compile(r"(?<![\w.])(\d+)\s*(?:days?\b|ദിവസം|ദിവസങ്ങൾ|दिन|din\b)")
_SHELF = re.compile(r"(?<!\w)[a-z]-?\d+(?!\w)")
_BAD = "I couldn’t verify the quantities and dates. Check the delivery details."


def _unit(x):
    return product_guide._UNIT.get(x.casefold(), x.casefold())


def _reference(cat, label):
    sku = cat.item(label)
    if not sku:
        raise ValueError("That product is not in this shop. Check the name or add a new item.")
    return sku


def _validate_dates(action, text, day):
    """Bind each date to what it describes before quantities are compared."""
    expiry = (
        r"\b(?:expir(?:y|ation|es?|ing)|best before|use by|shelf life)\b"
        r"|കാലാവധി|എക്സ്പയറി|एक्सपायरी|एक्सपायर|समाप्ति"
    )
    due = r"\bdue\b|देय|भुगतान की तारीख|അടയ്ക്കേണ്ട തീയതി"
    role = rf"(?P<role>{expiry}|{due})"
    value = rf"(?P<value>\d{{4}}-\d{{2}}-\d{{2}}|{_DAYS.pattern}|today|tomorrow|आज|कल|ഇന്ന്|നാളെ)"
    today = date.fromisoformat(day)
    dates = {}
    offsets = {}

    def bind(match):
        field = "due" if re.fullmatch(due, match["role"]) else "expiry"
        if field in dates:
            raise ValueError(_BAD)
        token = match["value"]
        if days := _DAYS.fullmatch(token):
            offset = int(days[1])
            if not 0 < offset <= 3650:
                raise ValueError(_BAD)
            offsets[field] = offset
            dates[field] = (today + timedelta(days=offset)).isoformat()
        elif token in ("today", "आज", "ഇന്ന്"):
            dates[field] = day
        elif token in ("tomorrow", "कल", "നാളെ"):
            dates[field] = (today + timedelta(days=1)).isoformat()
        else:
            dates[field] = date.fromisoformat(token).isoformat()
        return " "

    join = r"(?: date)?(?: is| will be)?(?: on| by| after| in| of)?[\s:]+"
    remaining = re.sub(role + join + value + r"(?![\w-])", bind, text)
    duration = rf"(?P<value>{_DAYS.pattern})"
    remaining = re.sub(duration + r"\s+(?:की |में |കഴിഞ്ഞ് )?" + role, bind, remaining)
    if (
        _DAYS.search(remaining)
        or re.search(role + r"|\d{4}-\d{2}-\d{2}", remaining)
        or (offsets and re.search(r"\bago\b", remaining))
    ):
        raise ValueError(_BAD)

    claimed_days = action.pop("expiryDays", 0)
    if claimed_days and claimed_days != offsets.get("expiry"):
        raise ValueError(_BAD)
    for field in ("expiry", "due"):
        claim = action.get(field)
        expected = dates.get(field)
        if expected is None:
            if (
                field == "expiry"
                and claim in ("today", day)
                and re.search(r"\btoday\b|आज|ഇന്ന്", text)
            ):
                # An arrival date alone never establishes a shelf life.
                action.pop("expiry")
            elif claim is not None:
                raise ValueError(_BAD)
            continue
        if claim is not None:
            claim = language.normalize(claim)
            accepted = {expected}
            if field in offsets:
                n = offsets[field]
                accepted.add(str(n))
                relative = re.fullmatch(
                    r"(?:in |after )?(" + _DAYS.pattern + r")(?: from (?:now|today))?", claim
                )
                if relative and int(relative[2]) == n:
                    accepted.add(claim)
            if expected == day:
                accepted.add("today")
            elif expected == (today + timedelta(days=1)).isoformat():
                accepted.add("tomorrow")
            if claim not in accepted:
                raise ValueError(_BAD)
        action[field] = expected
    return remaining


def _pack_count(previous, number):
    action = dict(previous)
    pack = action.pop("_pack")
    action["qty"] = count(count(number) * count(pack["count"]))
    return action


def _receive(raw, cat, text, day, previous):
    action = dict(raw)
    wording = language.normalize(text)
    if receiving._NEGATIVE.search(wording) or re.search(r"(^|\s)[−-]\s*\d", wording):
        raise ValueError("Check the received quantity. Stock hasn't changed.")
    sku = _reference(cat, action["item"]) if action.get("item") else (previous or {}).get("item")
    if not sku:
        raise ValueError("Which product arrived?")
    if previous and previous["item"] != sku:
        raise ValueError("Finish or cancel the open delivery before receiving another item.")
    p = next(p for p in cat.products if p["id"] == sku)
    action["item"] = sku
    spoken = _validate_dates(action, wording, day)
    shelf = (p.get("shelf") or "").casefold().replace(" ", "")
    inferred = action.pop("shelf", None)
    if inferred and inferred.casefold().replace(" ", "") != shelf:
        raise ValueError("Check the shelf in Stock.")
    labels = set()
    for label in sorted(cat.names, key=len, reverse=True):
        spoken, n = remove_label(spoken, label)
        if n:
            labels.add(_reference(cat, label))
    if (labels and labels != {sku}) or (not labels and not previous):
        raise ValueError("Check the product name and pack. I couldn’t verify that match.")
    if any(code != shelf for code in _SHELF.findall(spoken)):
        raise ValueError("Check the shelf in Stock.")
    spoken = _SHELF.sub(" ", spoken)
    actual = Counter(Decimal(x) for x in sarvam.numbers(spoken))
    stated = Counter(
        Decimal(str(action[k]))
        for k in ("qty", "cost", "paid", "perPack")
        if action.get(k) is not None
    )
    if action.get("perPack") == 1 and not actual[1]:
        action.pop("perPack")
        stated[1] -= 1
    if (
        action.get("paid") == 0
        and not actual[0]
        and not re.search(r"unpaid|credit|paid|payment|supplier", wording)
        and not previous
        and "supplier" not in action
    ):
        action.pop("paid")
        stated[0] -= 1
    if (
        action.get("paid") == 0
        and not actual[0]
        and re.search(r"\bunpaid\b|\bon credit\b", wording)
    ):
        stated[0] -= 1
    if stated != actual or action.get("full") and not re.search(r"\bfull(?:y)?\b", wording):
        raise ValueError(_BAD)
    if "supplier" in action:
        action["supplier"] = cat.account(action["supplier"], "supplier")
        if previous and previous.get("supplier") and previous["supplier"] != action["supplier"]:
            raise ValueError("Cancel this delivery before switching suppliers.")
    unit = _unit(action.pop("unit", p["unit"]))
    stated_units = {
        _unit(x)
        for x in re.sub(r"(?<=\d)(?=[a-z])", " ", spoken).split()
        if x in product_guide._UNIT and x != "can"
    }
    if len(stated_units) > 1:
        raise ValueError("Check the units and package size.")
    if stated_units:
        unit = next(iter(stated_units))
    if previous and previous.get("_pack"):
        if "qty" in action and "perPack" not in action and re.search(r"\b(?:per|each)\b", wording):
            action["perPack"] = action.pop("qty")
        if set(action) - {"item", "type", "perPack"} or "perPack" not in action:
            raise ValueError("How many selling units are in each package?")
        return _pack_count(previous, action["perPack"])
    merged = {**(previous or {}), **action}
    if "paid" in action:
        merged.pop("full", None)
    if action.get("full"):
        merged.pop("paid", None)
    if unit != _unit(p["unit"]):
        if unit in {"kg", "litre", "g", "ml"} or "qty" not in action:
            raise ValueError("Please give the quantity in " + p["unit"] + ".")
        if "cost" in action or "paid" in action:
            raise ValueError("Give the quantity and cost per selling unit.")
        merged["_pack"] = {"count": count(merged.pop("qty")), "unit": unit}
        if "perPack" in merged:
            return _pack_count(merged, merged.pop("perPack"))
    if "perPack" in merged:
        raise ValueError(_BAD)
    return merged


def _payload(b, shop, selected, previous, hint):
    context = []
    for turn in [*b.history, b.context]:
        if not turn:
            continue
        ref = turn.model_dump(exclude_none=True, exclude={"revision", "account"})
        if turn.item:
            ref["item"] = shop["products"].get(turn.item, {}).get("name")
        if not context or context[-1] != ref:
            context.append(ref)
    pending = None
    if previous:
        pending = {
            "item": shop["products"][previous["item"]]["name"],
            "missing": receiving.prepare(dict(previous), selected) or "correction",
        }
    return dict(
        utterance=b.text,
        catalogue=selected,
        history=context,
        learnedHint=hint,
        pendingDelivery=pending,
        newProduct=b.guide.model_dump(exclude_none=True) if b.guide else None,
        openBill=bool(b.draft),
    )


def _sale_terms(raw, text, cat):
    """Resolve a spoken account locally. The model never gets a list of people."""
    wording = language.normalize(text)
    if "due" in raw and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw["due"]):
        if not re.search(r"\bdue\b|देय|അടയ്ക്കേണ്ട|\d{4}-\d{2}-\d{2}", wording) and "paid" in raw:
            raw.pop("due")
        else:
            raise ValueError("Check the due date before saving this bill.")
    if not ("paid" in raw or raw.get("method") == "credit" or raw.get("customer")):
        return
    matches = {
        person["id"]: alias
        for person in cat.accounts
        if person["kind"] == "customer"
        for alias in [person["name"], *person.get("aliases", [])]
        if remove_label(wording, language.normalize(alias))[1]
    }
    if len(matches) > 1:
        raise ValueError("Choose one customer before applying credit.")
    if matches:
        account, alias = next(iter(matches.items()))
        if raw.get("customer") and cat.account(raw["customer"], "customer") != account:
            raise ValueError("Check which customer owes this balance.")
        raw["customer"] = alias
    methods = {language._BILL_WORDS.get(w, w) for w in re.findall(r"[^\s.,।]+", wording)} & {
        "cash",
        "upi",
    }
    if methods and methods != {raw.get("method", "cash")}:
        raise ValueError("Check the payment method before applying credit.")


def interpret(interpreter, shop, day, previous, db):
    i = interpreter
    b = i.turn
    cat = language.Catalog(i.products, list(i.accounts))
    text = b.text.strip()
    if b.guide is not None:
        state = b.guide.model_dump(exclude_none=True)
        field = next((k for k in product_guide._REQUIRED if k not in state), None)
        if b.answerField and b.answerField != field:
            raise ValueError("The question has changed. Please review the current item.")
        if field and (
            b.answerField
            or (field in ("qty", "price") and re.fullmatch(r"\d+(?:\.\d{1,2})?", text))
            or (field == "unit" and text.casefold() in product_guide._UNIT)
        ):
            i.route = "local"
            try:
                if field == "name":
                    fields = {"name": product_guide._name(text, i.products)}
                elif field == "unit" and b.answerField:
                    fields = {"unit": text}
                else:
                    fields = product_guide._parse(text, field)
                if set(fields) != {field}:
                    raise ValueError
                state = product_guide.Guide.model_validate({**state, **fields}).model_dump(
                    exclude_none=True
                )
            except (LookupError, ValueError):
                return product_guide._reply(state, b.lang, "retry")
            if not all(k in state for k in product_guide._REQUIRED):
                return product_guide._reply(state, b.lang)
            return {"type": "product", **state}
    if previous and previous.get("_pack"):
        # A typed field or its unambiguous spoken equivalent is bound to this receipt only.
        response = language.normalize(text)
        for label in sorted(cat.names, key=len, reverse=True):
            if cat.names[label] == {previous["item"]}:
                response = remove_label(response, label)[0]
        number = sarvam.numbers(response)
        words = response.split()
        package = previous["_pack"]["unit"]
        if (
            len(number) == 1
            and number[0].isdigit()
            and (
                words == number
                or (
                    set(words).intersection({"per", "each"})
                    and all(
                        w == number[0]
                        or w in {"per", "each", "in"}
                        or _unit(w) in {package, "piece"}
                        for w in words
                    )
                )
            )
        ):
            i.route = "local"
            return _pack_count(previous, int(number[0]))
    if b.context and b.context.kind == "credit":
        from app.reports import balances

        if follow := balances.follow_up(text, b.context, shop, b.lang):
            i.route = "local"
            return follow
    owner = retrieval.scope(i.user, i.key)
    binding = None
    if not (previous or b.guide or b.reconsider or b.draft or b.context or b.history):
        if recipe := learning.lookup(db, i.user.shop_id, text, i.key):
            i.route = "remembered"
            return recipe
        binding = patterns.bind(text, i.products, i.user, i.key, b.inputLang or b.lang, "counter")
        if binding and (intent := binding.recall(i.rules, ("receive", "buy", "sale"))):
            i.route = "remembered"
            return binding.action(intent)
    vector, selected, hint = retrieval.retrieve(text, i.products, shop, owner)
    i.route = "model"
    data = _payload(b, shop, selected, previous, hint)
    try:
        raw = planner.extract(data, i.key, i.charge)
        if raw["type"] in ("sale", "change", "credit_request", "payment") and not sarvam.numbers(
            language.normalize(text)
        ):
            raise planner.InvalidPlan
        if raw["type"] == "query":
            for role in ("customer", "supplier"):
                if role not in raw:
                    continue
                if not any(
                    a["kind"] == role
                    and raw[role].casefold()
                    in {v.casefold() for v in [a["name"], *a.get("aliases", [])]}
                    for a in cat.accounts
                ):
                    raise planner.InvalidPlan
            if raw.get("item") and raw.get("topic") not in questions.PRODUCT:
                if raw.get("topic") not in ("items_sold", "revenue"):
                    raise planner.InvalidPlan
        if raw["type"] == "clarify":
            raise planner.InvalidPlan
    except planner.InvalidPlan:
        raw = planner.report_only(data, i.key, i.charge)
    kind = raw["type"]
    if kind == "cancel":
        if previous:
            return {"type": "discard_receipt"}
        if b.guide:
            return product_guide._reply({}, b.lang, "cancel")
        raise ValueError("There is no delivery or new item to cancel.")
    if kind == "orders":
        return {"kind": "navigate", "tab": "orders"}
    if kind == "clarify":
        raise ValueError("I’m unsure which change or report you want. Nothing was saved.")
    if kind == "sale":
        _sale_terms(raw, text, cat)
    for key in ("customer", "supplier", "name", "barcode"):
        if key in raw and language.normalize(raw[key]) not in language.normalize(text):
            raise ValueError("Check the name or barcode before continuing.")
    if kind == "query":
        if raw.get("item") in ("ALL", "all"):
            raw.pop("item")
        if raw.get("item"):
            label = language.normalize(raw["item"])
            choices = {cat.item(k) for k in cat.names if remove_label(label, k)[1]}
            if len(choices) == 1 and not re.search(r"\d", label):
                raw["item"] = choices.pop()
            else:
                raw["item"] = _reference(cat, label)
        if raw.get("topic") == "items_sold" and raw.get("item"):
            raw["topic"] = "units"
        return raw
    if b.reconsider:
        raise ValueError("Please ask a read-only question.")
    if re.search(
        r"\b(?:never|don't|do not|didn't|if|hypothetically|maybe)\b|मत |नहीं|ചേർക്കരുത്",
        text.casefold().replace("’", "'"),
    ):
        raise ValueError("No changes were made. Please check your request.")
    if kind in ("sale", "change", "buy", "product", "pickup", "watch", "shared"):
        labels = [line["item"] for line in raw.get("items", [])]
        if raw.get("item"):
            labels.append(raw["item"])
        words = language.normalize(text)
        named = {cat.item(k) for k in cat.names if remove_label(words, k)[1]}
        if any(_reference(cat, label) not in named for label in labels):
            raise ValueError("I can’t verify that product in your request. Choose it in Stock.")
    if kind in ("product", "credit_request", "request", "buy", "payment", "sale", "change"):
        amounts = [v for k, v in raw.items() if k in language._MONEY_FIELDS or k == "qty"]
        amounts.extend(line["qty"] for line in raw.get("items", []))
        available = Counter(Decimal(n) for n in sarvam.numbers(language.normalize(text)))
        if Counter(Decimal(str(n)) for n in amounts if n) - available:
            raise ValueError("Please check the amount and quantity.")
    if kind == "receive":
        try:
            action = _receive(raw, cat, text, day, previous)
        except ValueError:
            # The model sometimes invents an absolute date or a package multiplier.
            # Recover only a non-executable question. Dates must be independently bound
            # to an explicit source span and all remaining numbers must still match.
            if previous or not set(raw) <= {
                "type",
                "item",
                "shelf",
                "unit",
                "qty",
                "perPack",
                "expiry",
                "expiryDays",
            }:
                raise
            base = {k: v for k, v in raw.items() if k not in {"expiry", "expiryDays", "perPack"}}
            action = _receive(base, cat, text, day, None)
            if "_pack" not in action or "expiry" not in action or "qty" in action:
                raise
    elif previous:
        raise ValueError("Finish or cancel your open delivery first.")
    elif kind == "product" and "item" not in raw:
        data = {k: v for k, v in raw.items() if k != "type"}
        for k in ("price", "cost", "qty"):
            if k in data and str(data[k]) not in sarvam.numbers(language.normalize(text)):
                raise ValueError("Check the product quantities and prices.")
        if data.get("expiry") and data["expiry"] not in text:
            raise ValueError("Give the exact expiry as YYYY-MM-DD.")
        if set(data) - set(product_guide.Guide.model_fields):
            return language._validate(raw, cat, text)
        state = b.guide.model_dump(exclude_none=True) if b.guide else {}
        result = product_guide.Guide.model_validate({**state, **data}).model_dump(exclude_none=True)
        if result.get("name") and cat.item(result["name"]):
            return product_guide._reply(state, b.lang, "duplicate")
        if not all(k in result for k in product_guide._REQUIRED):
            return product_guide._reply(result, b.lang)
        return {"type": "product", **result}
    else:
        if (
            raw.get("due")
            and raw["due"] not in text
            or raw.get("expiry")
            and raw["expiry"] not in text
        ):
            raise ValueError("Give the exact date as YYYY-MM-DD.")
        if kind in {"shared", "pickup", "resolve_credit", "undo"}:
            if "item" in raw:
                raw["item"] = _reference(cat, raw["item"])
            if kind == "pickup" and str(raw.get("qty")) not in sarvam.numbers(
                language.normalize(text)
            ):
                raise ValueError("Check the pickup quantity.")
            return raw
        action = language._validate(raw, cat, text)
    if binding and kind in ("receive", "sale", "buy") and action == binding.action(kind):
        i.candidate = binding.fingerprint
    if (
        binding
        and not (previous or b.guide or b.draft)
        and not set(action).intersection(
            {"customer", "supplier", "paid", "cost", "expiry", "due", "_pack", "full"}
        )
    ):
        i.sample = retrieval.sample(owner, vector, kind)
    return action
