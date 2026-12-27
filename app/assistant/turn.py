"""Bind model proposals to the authorized catalogue, dates, quantities and pending review."""

import re
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from app.platform import checks
from app.shop.domain import count

from . import (
    aliases,
    evidence,
    language,
    learning,
    patterns,
    planner,
    product_guide,
    receiving,
    retrieval,
    sarvam,
    variants,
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
    # A pack size said with the product ("oil 500 ml") describes the product, not the quantity.
    sizes = set(re.findall(language._SIZE, language.normalize(p["name"])))
    for size in re.findall(language._SIZE, spoken) if sizes else ():
        if size not in sizes:
            raise ValueError(
                f"This shop stocks {p['name']}, not a {size} pack. "
                "If this is a new product, say “new product” with its name and size."
            )
        spoken, _ = remove_label(spoken, size)
    if any(code != shelf for code in _SHELF.findall(spoken)):
        raise ValueError("Check the shelf in Stock.")
    spoken = _SHELF.sub(" ", spoken)
    actual = Counter(Decimal(x) for x in sarvam.numbers(spoken))
    stated = Counter(
        Decimal(str(action[k]))
        for k in ("qty", "cost", "paid", "perPack")
        if action.get(k) is not None
    )
    # A count that was never said ("some oil", or only the pack size in "oil 500 ml") is
    # asked for instead of guessed. Other invented numbers are still rejected below.
    if (qty := action.get("qty")) is not None and not actual[Decimal(str(qty))] and not previous:
        stated[Decimal(str(action.pop("qty")))] -= 1
        if _unit(action.get("unit", p["unit"])) in {"ml", "litre", "g", "kg"}:
            action.pop("unit", None)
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
    evidence.check_money_roles(spoken, action)
    if "supplier" in action:
        action["supplier"] = cat.account(action["supplier"], "supplier")
        if previous and previous.get("supplier") and previous["supplier"] != action["supplier"]:
            raise ValueError("Cancel this delivery before switching suppliers.")
    spoken_unit = action.pop("unit", p["unit"])
    unit = _unit(spoken_unit)
    if (
        action.get("perPack")
        and unit != _unit(p["unit"])
        and not (
            remove_label(spoken, spoken_unit.casefold())[1]
            or any(_unit(w) == unit for w in spoken.split())
            or remove_label(spoken, spoken_unit.casefold() + "s")[1]
        )
    ):
        raise ValueError("Check the package unit and quantity.")
    stated_units = {
        _unit(x)
        for x in re.sub(r"(?<=\d)(?=[a-z])", " ", spoken).split()
        if x in product_guide._UNIT and x != "can" and not (x == "each" and action.get("perPack"))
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
        history=context[::-1],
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
    methods = {language._BILL_WORDS.get(w, w) for w in re.findall(r"[^\s.,।]+", wording)} & {
        "cash",
        "upi",
    }
    if len(methods) > 1:
        names = ", ".join(line["item"] for line in raw.get("items", []) if cat.item(line["item"]))
        raise ValueError(
            f"{names} · A bill can have one payment method plus credit. Check the payment split."
        )
    if methods and "method" not in raw:
        raw["method"] = next(iter(methods))
    if methods and raw.get("method") not in methods:
        raise ValueError("Check the payment method before applying credit.")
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
    if not matches and raw.get("method") != "credit" and not {"paid", "due"}.intersection(raw):
        raw.pop("customer", None)
        return
    if not matches and (raw.get("customer") or "paid" in raw or raw.get("method") == "credit"):
        products = ", ".join(row["item"] for row in raw.get("items", []))
        raise ValueError(
            f"{products} · Choose or add the customer in Credit before putting this on their account."
        )
    if matches:
        account, alias = next(iter(matches.items()))
        if raw.get("customer") and cat.account(raw["customer"], "customer") != account:
            raise ValueError("Check which customer owes this balance.")
        raw["customer"] = alias


def interpret(interpreter, shop, day, previous, db):
    i = interpreter
    b = i.turn
    cat = language.Catalog(i.products, list(i.accounts))
    text = evidence.corrected(b.text.strip(), cat)
    variants.extend(cat, language.normalize(text))
    text = evidence.expand_measures(text, cat)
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
    if previous and "qty" not in previous and not previous.get("_pack"):
        # The open delivery asked how many arrived. A bare count, or a count with the
        # product's own unit, answers it without asking the model to reread the shop.
        unit = next(p["unit"] for p in cat.products if p["id"] == previous["item"])
        words = language.normalize(text).split()
        number = sarvam.numbers(" ".join(words))
        if (
            len(number) == 1
            and number[0].isdigit()
            and int(number[0]) > 0
            and all(w == number[0] or _unit(w) == _unit(unit) for w in words)
        ):
            i.route = "local"
            return {**previous, "qty": int(number[0])}
    if not (b.guide or b.reconsider or previous):
        from app.reports import balances, grounding

        if follow := balances.follow_up(text, b.context, shop, b.lang):
            i.route = "local"
            return follow
        if b.context and not b.draft and (follow := grounding.follow_up(text, b.context, shop)):
            i.route = "local"
            return follow
    direction_declined = False
    if not (
        previous or b.draft or b.guide or b.reconsider or evidence.NEGATION.search(text.casefold())
    ):
        # Reconcile explicit ledger transfers only when both identity and direction are proven.
        wording = language.normalize(text)
        numbers = sarvam.numbers(wording)
        parties = [
            entry
            for entry in cat.accounts
            if any(
                remove_label(wording, language.normalize(name))[1]
                for name in [entry["name"], *entry.get("aliases", [])]
            )
        ]
        if (
            len(numbers) == 1
            and len(parties) == 1
            and not any(remove_label(wording, name)[1] for name in cat.names)
            and not re.search(r"(?:^|[\s₹])[-−]\s*\d", wording)
        ):
            party = parties[0]
            role = party["kind"]
            i.route = "model"
            move = planner.ledger_move(text, role, i.key, i.charge, b.inputLang or b.lang)
            direction_declined = move["direction"] == "other"
            if not direction_declined:
                if (
                    move["direction"]
                    != {"customer": "received_from_customer", "supplier": "paid_to_supplier"}[role]
                ):
                    raise ValueError(
                        "Who paid whom? Check the customer or supplier before continuing."
                    )
                method = move["method"]
                spoken_methods = set(re.findall(r"\b(?:upi|cash)\b", wording))
                if len(spoken_methods) > 1 or (
                    spoken_methods and method != "unspecified" and method not in spoken_methods
                ):
                    raise ValueError("Check the payment method.")
                if method == "unspecified":
                    method = next(iter(spoken_methods), None)
                payment = {
                    "type": "payment",
                    role: party["id"],
                    "amount": language.parse_amount(numbers[0]),
                }
                if method:
                    payment["method"] = method
                return payment
    owner = retrieval.scope(i.user, i.key)
    binding = None
    if not (
        previous
        or b.guide
        or b.reconsider
        or b.draft
        or b.context
        or b.history
        or evidence.NEGATION.search(text.casefold())
        or text != b.text.strip()
    ):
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
    data["utterance"] = text
    data["namedCustomer"] = any(
        a["kind"] == "customer"
        and any(
            remove_label(language.normalize(text), language.normalize(alias))[1]
            for alias in (a["name"], *a.get("aliases", ()))
        )
        for a in cat.accounts
    )
    if binding and not any(
        remove_label(language.normalize(text), language.normalize(a["name"]))[1]
        for a in cat.accounts
    ):
        data["binding"] = {"item": binding.name, "qty": binding.qty}
    if not previous and not b.draft and not b.guide:
        normalized = language.normalize(text)
        mentions = {
            sku
            for label, ids in cat.names.items()
            if label in normalized and remove_label(normalized, label)[1]
            for sku in ids
        }
        if mentions and all(
            len(ids) == 1
            for label, ids in cat.names.items()
            if label in normalized and remove_label(normalized, label)[1]
        ):
            rest, actual = evidence.without_products(normalized, cat, mentions)
            values = sarvam.numbers(_SHELF.sub(" ", rest))
            data["mentioned"] = [p["name"] for p in selected if p["id"] in actual]
            if len(actual) == 1 and len(values) == 1:
                sku = next(iter(actual))
                data["singleLine"] = {
                    "item": shop["products"][sku]["name"],
                    "qty": language.parse_amount(values[0]),
                }
    simple = None
    if not (previous or b.draft or b.guide or b.history or b.context or b.reconsider):
        simple = evidence.counter_line(text, cat)
    if simple:
        raw = simple
        i.route = "local"
    else:

        def expand(paraphrase):
            if len(selected) < len(i.products) and not data.get("mentioned") and paraphrase.strip():
                retrieval_candidates = retrieval.shortlist(paraphrase, i.products, owner=owner)
                ids = {p["id"] for p in selected}
                selected.extend([p for p in retrieval_candidates if p["id"] not in ids][:8])

        raw = planner.extract(data, i.key, i.charge, expand)
    checks.proposal(raw)
    if raw.get("type") == "product" and not raw.get("item") and not b.guide:
        raw = evidence.new_fields(raw, text)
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
        raise sarvam.Unresolved("I’m unsure which change or report you want. Nothing was saved.")
    if kind != "query" and evidence.NEGATION.search(text.casefold().replace("’", "'")):
        raise ValueError("No changes were made. Please check your request.")
    if kind == "sale":
        evidence.check_money_roles(language.normalize(text), raw)
        if (
            raw.get("paid") == 0
            and not raw.get("customer")
            and raw.get("method", "cash") == "cash"
            and not re.search(
                r"credit|unpaid|paid|owe|due|balance|बाकी|കടം|ബാക്കി|उधार", language.normalize(text)
            )
        ):
            raw.pop("paid")
        _sale_terms(raw, text, cat)
        if raw.get("items") and not {"paid", "customer", "due"}.intersection(raw):
            raw["items"] = evidence.source_order(text, raw["items"], cat)
        evidence.check_assignments(text, raw.get("items", []), cat)
    if kind == "promise":
        people = [
            a
            for a in cat.accounts
            if any(
                remove_label(language.normalize(text), language.normalize(n))[1]
                for n in [a["name"], *a.get("aliases", [])]
            )
        ]
        if len(people) != 1:
            raise ValueError("Choose the account and give the exact date of the promise.")
        person = people[0]
        if not raw.get("due") or raw["due"] not in text:
            raise ValueError(
                f"{person['name']} · What exact date did they promise to pay? Use YYYY-MM-DD."
            )
        if (
            raw.get(person["kind"])
            and cat.account(raw[person["kind"]], person["kind"]) != person["id"]
        ):
            raise ValueError("Check the account before recording the promise.")
        return {"type": "promise", person["kind"]: person["id"], "due": raw["due"]}
    for key in ("customer", "supplier", "name", "barcode"):
        if (
            kind != "query"
            and key in raw
            and not remove_label(language.normalize(text), language.normalize(raw[key]))[1]
        ):
            raise ValueError("Check the name or barcode before continuing.")
    if kind == "payment":
        if direction_declined:
            raise ValueError("Was this money received or paid? No payment was recorded.")
        roles = [role for role in ("customer", "supplier") if raw.get(role)]
        if len(roles) != 1 or not raw.get("amount"):
            raise ValueError("Who paid whom, and how much? No payment was recorded.")
        role = roles[0]
        matches = [
            a
            for a in cat.accounts
            if any(
                remove_label(language.normalize(text), language.normalize(name))[1]
                for name in [a["name"], *a.get("aliases", [])]
            )
        ]
        if not matches:
            from difflib import get_close_matches

            by_name = {
                language.normalize(a["name"]): a["name"] for a in cat.accounts if a["kind"] == role
            }
            options = get_close_matches(language.normalize(raw[role]), by_name, n=3, cutoff=0.7)
            if options:
                raise ValueError(
                    "Check the account name. Did you mean "
                    + " or ".join(by_name[o] for o in options)
                    + "? No payment was recorded."
                )
        if len(matches) != 1 or matches[0]["kind"] != role:
            raise ValueError("Check the account name and whether you paid or received money.")
        if cat.account(raw[role], role) != matches[0]["id"]:
            raise ValueError("Check the account before recording this payment.")
    if kind == "query":
        if raw.get("item"):
            raw["item"] = evidence.resolve_unit_label(raw["item"], cat)
        if (
            raw.get("topic") == "credit"
            and sarvam.numbers(language.normalize(text))
            and not b.context
        ):
            raise ValueError("Did you want to record a payment or check the outstanding balance?")
        if raw.get("item") in ("ALL", "all"):
            raw.pop("item")
        if raw.get("item"):
            sku = cat.item(raw["item"])
            active = b.context.item if b.context and b.context.item in shop["products"] else None
            _, named = evidence.without_products(
                language.normalize(text), cat, set(shop["products"])
            )
            if not named and active and sku == active and evidence.context_reference(text):
                raw["item"] = active
            elif (
                not named
                and active
                and not sku
                and evidence.context_reference(raw["item"])
                and evidence.context_reference(text)
            ):
                raw["item"] = active
            else:
                try:
                    evidence.bind(
                        text, raw, cat, selected, i.key, i.charge, verified=data.get("extracted")
                    )
                except aliases.ProductChoice as exc:
                    # Questions never teach names, so the question must not promise to.
                    raise aliases.ProductChoice(
                        exc.phrase, exc.options, aliases.question(exc.phrase, [], remember=False)
                    ) from None
                raw["item"] = _reference(cat, raw["item"])
        elif raw.get("topic") in {
            "units",
            "stock",
            "price",
            "profit",
            "expiry",
            "forecast",
            "inventory",
            "restock",
        }:
            _, named = evidence.without_products(
                language.normalize(text), cat, set(shop["products"])
            )
            if len(named) > 1:
                raise ValueError("Choose one product and pack for this report.")
            if named:
                raw["item"] = next(iter(named))
        if raw.get("topic") == "items_sold" and raw.get("item"):
            raw["topic"] = "units"
        return raw
    if b.reconsider:
        raise ValueError("Please ask a read-only question.")
    if not previous and kind in (
        "sale",
        "change",
        "buy",
        "product",
        "pickup",
        "watch",
        "shared",
        "receive",
        "writeoff",
    ):
        evidence.bind(text, raw, cat, selected, i.key, i.charge, verified=data.get("extracted"))
    if not previous and (
        kind in {"receive", "writeoff"} or (kind == "product" and raw.get("item") and "qty" in raw)
    ):
        evidence.require_stock_instruction(text, cat)
    if kind in {"receive", "product", "buy", "writeoff", "sale", "change", "payment"} and re.search(
        r"(?:^|[\s₹])[-−]\s*\d", language.normalize(text)
    ):
        raise ValueError("Check the quantity and amount. Nothing was saved.")
    if kind == "writeoff":
        sku = _reference(cat, raw.get("item", ""))
        rest, _ = evidence.without_products(language.normalize(text), cat, {sku})
        if not raw.get("qty") or sarvam.numbers(rest) != [str(raw["qty"])]:
            raise ValueError("How much stock was damaged or lost?")
        evidence.verify_measures(rest, [(shop["products"][sku], raw["qty"])])
        return {"type": "writeoff", "item": sku, "qty": raw["qty"]}
    if kind in ("product", "credit_request", "request", "buy", "payment", "sale", "change"):
        amounts = [v for k, v in raw.items() if k in language._MONEY_FIELDS or k == "qty"]
        amounts.extend(line["qty"] for line in raw.get("items", []))
        number_source = language.normalize(text)
        if kind in {"product", "buy"} and raw.get("item"):
            number_source, _ = evidence.without_products(
                number_source, cat, {_reference(cat, raw["item"])}
            )
            number_source = _SHELF.sub(" ", number_source)
            number_source = re.sub(r"\b\d{4}-\d\d-\d\d\b", " ", number_source)
            number_source = re.sub(language._SIZE, " ", number_source)
            if kind == "product":
                evidence.check_money_roles(number_source, raw)
        available = Counter(Decimal(n) for n in sarvam.numbers(number_source))
        if (
            kind == "product"
            and raw.get("item")
            and set(raw) <= {"type", "item", "qty", "unit"}
            and not available
            and not previous
        ):
            # A stock count needs a number. With none said ("add some oil 500 ml") the
            # request is a delivery whose count is asked for; the review shows the change.
            raw, kind = {"type": "receive", "item": raw["item"]}, "receive"
        elif Counter(Decimal(str(n)) for n in amounts if n or kind == "product") - available:
            named = [cat.item(line.get("item", "")) for line in raw.get("items", [])]
            if (
                kind == "sale"
                and len(named) == 1
                and named[0]
                and not sarvam.numbers(re.sub(language._SIZE, " ", language.normalize(text)))
            ):
                # "Add some oil 500 ml" can mean the bill or the shelf, and no count was said.
                raise ValueError(
                    f"{shop['products'][named[0]]['name']} · How many? Say a number for the bill, "
                    "or say “to stock” to add a delivery."
                )
            raise ValueError("Please check the amount and quantity.")
    if kind == "receive":
        try:
            action = _receive(raw, cat, text, day, previous)
        except ValueError as error:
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
            try:
                action = _receive(base, cat, text, day, None)
            except ValueError:
                if str(error) == _BAD and raw.get("item") and cat.item(raw["item"]):
                    product = shop["products"][cat.item(raw["item"])]["name"]
                    raise ValueError(
                        f"{product} · Check the quantity and give an exact expiry or due date (YYYY-MM-DD)."
                    ) from error
                raise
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
