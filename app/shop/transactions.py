"""Preview and commit use precisely the same transaction rules."""

import re
from copy import deepcopy
from uuid import uuid4

from app.shop import graph
from app.shop.domain import (
    RuleError,
    account,
    available,
    batch,
    check,
    clean,
    count,
    daily,
    day_after,
    day_value,
    discard_expired,
    keys_for,
    line_value,
    money,
    norm,
    out_on,
    product,
    quantity,
    requested_item,
    rs,
    sellable,
    shared_on,
    start,
    take,
    view,
)

FIELDS = {
    "sale": "items customer method paid due",
    "change": "items",
    "product": "item name price cost qty unit aliases barcode shelf expiry photo",
    "receive": "item qty cost expiry supplier paid due",
    "writeoff": "item qty",
    "payment": "customer supplier amount method",
    "request": "name qty",
    "shared": "item",
    "pickup": "item qty method",
    "credit_request": "customer amount",
    "resolve_credit": "customer",
    "promise": "customer supplier due",
    "watch": "item enabled",
    "buy": "item qty",
    "undo": "",
    "reset": "",
    "query": "topic period item customer supplier view scope horizon",
    "clarify": "message",
}


def validate(a):
    check(
        isinstance(a, dict) and isinstance(a.get("type"), str) and a["type"] in FIELDS,
        "Choose an action to continue.",
    )
    check(
        not set(a) - {"type", *FIELDS[a["type"]].split()},
        "Check the details of this action.",
    )
    return a["type"]


def items(s, a, change=False):
    rows = a.get("items")
    check(
        isinstance(rows, list) and 1 <= len(rows) <= 50,
        "Choose between one and 50 items.",
    )
    result = {}
    for row in rows:
        check(
            isinstance(row, dict) and set(row) == {"item", "qty"},
            "Each line needs an item and a quantity.",
        )
        p = product(s, row["item"])
        n = quantity(row["qty"], p["unit"], change)
        if change:
            check(p["id"] not in result, "Enter one correction per item.")
        result[p["id"]] = quantity(round(result.get(p["id"], 0) + n, 3), p["unit"], change)
    return result


def customer_key(s, ref):
    name = clean(ref, "customer", 60)
    acc = s["accounts"].get(name)
    return norm(acc["name"] if acc and acc["kind"] == "customer" else name)


def combine(s, a, draft=None):
    t = validate(a)
    if t not in ("sale", "change"):
        return a
    current = {}
    base = {}
    if draft is not None:
        check(validate(draft) == "sale", "Select a bill first.")
        current = items(s, draft)
        base = deepcopy(draft)
    if draft:
        for field in ("paid", "method", "due"):
            if field in draft and field in a and a[field] != draft[field]:
                check(
                    field == "method"
                    and draft[field] == "cash"
                    and not draft.get("customer")
                    and "paid" not in draft,
                    "Check the payment details on this bill before changing them.",
                )
    if t == "change":
        check(current, "Select a bill before changing quantities.")
    for k, n in items(s, a, t == "change").items():
        if t == "change":
            check(k in current, "This item is not on the selected bill.")
            current[k] = n
        else:
            current[k] = quantity(round(current.get(k, 0) + n, 3), s["products"][k]["unit"])
    check(any(current.values()), "Use Cancel to clear this bill.")
    if draft and a.get("customer") and draft.get("customer"):
        check(
            customer_key(s, a["customer"]) == customer_key(s, draft["customer"]),
            "Start another bill for a different customer.",
        )
    return {
        **base,
        **a,
        "type": "sale",
        "items": [{"item": k, "qty": v} for k, v in current.items() if v],
    }


def bill_question(s, a, draft, *, explicit_add=False):
    """Offer interpretations of a spoken or typed follow-up before issuing a save token."""
    if not draft or a.get("type") not in ("sale", "payment"):
        return None
    check(validate(draft) == "sale", "Select a bill first.")
    current = items(s, draft)
    named = a.get("customer") and draft.get("customer")
    if named and customer_key(s, a["customer"]) != customer_key(s, draft["customer"]):
        return None

    def total(rows):
        return sum(line_value(s["products"][k]["price"], n) for k, n in rows.items())

    if a["type"] == "payment":
        if not named:
            return None
        amount = money(a.get("amount"))
        method = a.get("method", "cash")
        updated = {**draft, "paid": a["amount"], "method": method}
        if amount == total(current):
            updated.pop("due", None)
        return dict(
            kind="choice",
            title=f"Where does {rs(amount)} go?",
            lines=["Set the amount paid on this bill", "Collect against old credit"],
            choices=[updated, a],
        )

    incoming = items(s, a)
    complete = current.keys() <= incoming.keys()
    restated = named and ("paid" in a or "method" in a)
    if not restated and (not complete or explicit_add):
        return None
    other = {**draft, **a}
    if "method" in a and "paid" not in a:
        other.pop("paid", None)
        if a["method"] != "credit" and "due" not in a:
            other.pop("due", None)
    same_terms = all(other.get(k) == draft.get(k) for k in ("paid", "method", "due"))
    repeated = current == incoming and same_terms and not (a.get("customer") and not named)
    if repeated:
        other = combine(s, a, draft)
        title, label = "Same items again?", "Add the items again"
    else:
        title, label = "Which bill is right?", "Use revised bill"
    return dict(
        kind="choice",
        title=title,
        lines=[f"Keep this bill · {rs(total(current))}", f"{label} · {rs(total(items(s, other)))}"],
        choices=[draft, other],
    )


def who(s, a):
    check(
        bool(a.get("customer")) != bool(a.get("supplier")),
        "Choose one customer or supplier.",
    )
    role = "supplier" if a.get("supplier") else "customer"
    return account(s, role, a[role])


def add_debt(acc, due, amount):
    before = acc["balance"]
    acc["balance"] += amount
    if due:
        acc["due"] = min(due, acc["due"] or due)
    if due and acc["promise"] and due < acc["promise"]:
        acc["promise"] = None
    return f"{acc['name']} · {rs(before)} → {rs(acc['balance'])} outstanding" + (
        f" · due {acc['due']}" if acc["due"] else ""
    )


def sale(s, a, day, *, online_prices=None):
    d = s["days"].setdefault(day, daily())
    amount = 0
    lines = []
    quantities = items(s, a)
    for k, n in quantities.items():
        p = s["products"][k]
        price = p["price"] if online_prices is None else online_prices[k]
        value = line_value(price, n)
        check(value > 0, "The line total must be at least one paisa.")
        amount += value
        cost, missing, used = take(p, n, day)
        d["unknown"] += missing
        margin = line_value(price, round(n - missing, 3)) - cost
        d["profit"] += margin
        d["units"][k] = round(d["units"].get(k, 0) + n, 3)
        d["margins"][k] = d["margins"].get(k, 0) + margin
        lines.append(f"{n} × {p['name']} · {rs(value)} · {available(p, day)} left")
        if len(used) > 1:
            lines.append(" / ".join(used))
    method = a.get("method", "cash")
    check(method in ("cash", "upi", "credit"), "Choose cash, UPI or credit.")
    paid = money(a["paid"], True) if "paid" in a else (0 if method == "credit" else amount)
    check(paid <= amount, "Payment exceeds the bill.")
    check(method != "credit" or not paid, "Choose cash or UPI for the paid amount.")
    balance = amount - paid
    if online_prices is not None:
        d["online"] = d.get("online", 0) + paid
        d["pickups"] = d.get("pickups", 0) + 1
        d["pickupRevenue"] = d.get("pickupRevenue", 0) + paid
        lines.append(f"Online test payment · {rs(paid)}")
    elif paid:
        d[method] += paid
        lines.append(f"{method.upper() if method == 'upi' else 'Cash'} · {rs(paid)}")
    if balance:
        check(a.get("customer"), "Who owes the balance? Add a customer before continuing.")
        acc = account(s, "customer", a["customer"], True)
        for sku in quantities:
            graph.linked(s["products"][sku], "creditBills")
        lines.append(f"Credit · {rs(balance)}")
        lines.append(add_debt(acc, day_value(a.get("due"), day), balance))
        key = norm(acc["name"])
        if s["creditRequests"].get(key, {}).get("amount") == balance:
            del s["creditRequests"][key]
            lines.append(f"Close the matching {rs(balance)} credit request.")
    else:
        check(not a.get("due"), "A fully paid sale has no due date.")
        if a.get("customer"):
            name = clean(a["customer"], "customer", 60)
            lines.append(s["accounts"].get(name, {}).get("name", name))
    d["revenue"] += amount
    d["credit"] += balance
    d["sales"] += 1
    return f"Sale · {rs(amount)}", lines


def replenish(p, n, expiry, day):
    if n:
        if not sellable(p, day):
            previous = out_on(p)
            if not p["since"]:
                p["firstFull"] = day_after(day, 1)
            if previous:
                p.setdefault("firstFull", p["since"])
                p["gaps"] = sorted(
                    {
                        day_after(day, -i)
                        for i in range(31)
                        if day_after(day, -i) >= previous or day_after(day, -i) in p.get("gaps", [])
                    }
                )
            p["outOn"] = None
            p["since"] = day
        b = next(
            (b for b in p["batches"] if b["expiry"] == expiry and b["cost"] == p["cost"]),
            None,
        )
        if b:
            b["qty"] = round(b["qty"] + n, 3)
        else:
            p["batches"].append(batch(n, expiry, p["cost"]))
        check(sellable(p, day) <= 1_000_000, "Check the stock count.")


def edit_product(s, a, day):
    new = "item" not in a
    if new:
        p = dict(
            id=uuid4().hex,
            name=clean(a.get("name")),
            unit="piece",
            price=money(a.get("price")),
            cost=None,
            aliases=[],
            barcode="",
            shelf="",
            batches=[],
            since=None,
        )
    else:
        p = product(s, a["item"])
    old = deepcopy(p)
    if "photo" in a:
        photo = a["photo"]
        if photo is None:
            p.pop("photo", None)
        else:
            check(
                isinstance(photo, str) and re.fullmatch("[a-f0-9]{32}", photo),
                "Upload a product photo first.",
            )
            p["photo"] = photo
    if "name" in a:
        p["name"] = clean(a["name"])
    if "unit" in a:
        p["unit"] = clean(a["unit"], "unit", 24)
    for k in ("barcode", "shelf"):
        if k in a:
            p[k] = clean(a[k], k, 50) if a[k] != "" else ""
    if "aliases" in a:
        aliases = a["aliases"]
        check(isinstance(aliases, list) and len(aliases) <= 25, "Use up to 25 aliases.")
        p["aliases"] = list(dict.fromkeys(clean(x, "alias") for x in aliases))
    if "price" in a:
        p["price"] = money(a["price"])
    if "cost" in a and a["cost"] is not None:
        p["cost"] = money(a["cost"], True)
        for b in p["batches"]:
            if b["cost"] is None:
                b["cost"] = p["cost"]
    for other in s["products"].values():
        if other["id"] != p["id"]:
            check(
                not (keys_for(p) & keys_for(other)),
                f"Name, barcode or alias already belongs to {other['name']}.",
            )
    before = available(p, day)
    qty = quantity(a.get("qty", before), p["unit"], True)
    expiry = day_value(a.get("expiry"), day)
    if p.get("reserved"):
        check(
            not expiry and qty == before and p["name"] == old["name"] and p["unit"] == old["unit"],
            "This product is reserved for pickup. Receive deliveries or finish the order first.",
        )
    if expiry and qty <= before:
        check(
            qty == before and qty and len(p["batches"]) == 1,
            "Select a single batch or add stock with its expiry.",
        )
        p["batches"][0]["expiry"] = expiry
    if qty < before:
        take(p, round(before - qty, 3), day)
    else:
        replenish(p, round(qty - before, 3), expiry, day)
    check(new or p != old, "This item already has those details.")
    s["products"][p["id"]] = p
    lines = [
        f"{rs(p['price'])} per {p['unit']} · {before} → {qty} available",
        "Cost " + (rs(p["cost"]) if p["cost"] is not None else "unknown"),
    ]
    if not new and old["name"] != p["name"]:
        lines.append(f"Rename {old['name']} → {p['name']}")
    if old.get("photo") != p.get("photo"):
        verb = "Remove" if not p.get("photo") else "Replace" if old.get("photo") else "Add"
        lines.append(f"{verb} product photo")
    for key, label in [
        ("shelf", "Shelf"),
        ("barcode", "Barcode"),
        ("aliases", "Also called"),
    ]:
        if p[key] or old[key]:
            value = ", ".join(p[key]) if key == "aliases" else p[key]
            lines.append(f"{label} · {value or 'clear'}")
    if expiry:
        lines.append("Expiry · " + expiry)
    return ("Add " if new else "Update ") + p["name"], lines


def receive(s, a, day):
    p = product(s, a.get("item"))
    n = quantity(a.get("qty"), p["unit"])
    expiry = day_value(a.get("expiry"), day)
    before = available(p, day)
    if "cost" in a:
        p["cost"] = money(a["cost"], True)
    replenish(p, n, expiry, day)
    lines = [f"{before} → {available(p, day)} available"]
    if expiry:
        lines.append("Expiry · " + expiry)
    if p["cost"] is not None:
        value = line_value(p["cost"], n)
        paid = money(a["paid"], True) if "paid" in a else None
        if paid is None:
            check(not a.get("supplier") and not a.get("due"), "How much did you pay the supplier?")
            payment = "Payment not recorded"
        else:
            check(paid <= value, "Payment exceeds this delivery.")
            payment = f"{rs(paid)} paid"
        lines.append(f"{rs(p['cost'])} each · {rs(value)} total · {payment}")
        if paid is not None and paid < value:
            check(a.get("supplier"), "Add a supplier for the unpaid amount.")
            acc = account(s, "supplier", a["supplier"], True)
            graph.linked(p, "supplierCreditDeliveries")
            lines.append(add_debt(acc, day_value(a.get("due"), day), value - paid))
        else:
            check(not a.get("due"), "A paid delivery has no due date.")
            if a.get("supplier"):
                ref = clean(a["supplier"], "supplier", 60)
                lines.append(s["accounts"].get(ref, {}).get("name", ref))
    else:
        check(
            not any(k in a for k in ("supplier", "paid", "due")),
            "Enter the unit cost for a supplier delivery.",
        )
        lines.append("Purchase cost unknown")
    if a.get("supplier"):
        graph.linked(p, "supplierDeliveries")
    k = p["id"]
    rule = s["shopping"].get(k)
    if rule and not rule["watch"]:
        rule["qty"] = max(0, round(rule["qty"] - n, 3))
    return f"Receive {n} × {p['name']}", lines


def update(s, a, day):
    t = validate(a)
    if t == "sale":
        return sale(s, a, day)
    if t in ("shared", "pickup"):
        p = requested_item(s, a.get("item"), day)
        shared = shared_on(p, day)
        if t == "shared":
            check(
                not shared, "Already marked as shared. Record a pickup only when a customer buys."
            )
            p["sharedOn"] = day
            return f"Mark shared · {p['name']}", [
                f"{rs(p['price'])} each · track pickups for 7 days.",
                "Only mark this if you shared it. No message or sale is created.",
            ]
        check(shared, "Mark the stock update as shared before recording a pickup.")
        qty = count(a.get("qty"))
        check(a.get("method") in ("cash", "upi"), "Choose cash or UPI for this pickup.")
        bill = dict(items=[dict(item=p["id"], qty=qty)], method=a["method"])
        _, lines = sale(s, bill, day)
        d = s["days"][day]
        value = qty * p["price"]
        d["pickups"] = d.get("pickups", 0) + 1
        d["pickupRevenue"] = d.get("pickupRevenue", 0) + value
        return f"Pickup sale · {rs(value)}", [
            *lines,
            f"From your update on {shared}. This creates one new sale.",
        ]
    if t == "product":
        return edit_product(s, a, day)
    if t == "writeoff":
        p = product(s, a.get("item"))
        n = quantity(a.get("qty"), p["unit"])
        before = available(p, day)
        # Expired units can't be sold, so a write-off clears them before any sellable stock.
        expired_cost, expired_unknown, expired = discard_expired(p, n, day)
        rest = round(n - sum(k for k, _ in expired), 3)
        cost, unknown, used = take(p, rest, day) if rest else (0, 0, [])
        cost += expired_cost
        unknown = round(unknown + expired_unknown, 3)
        return f"Write off {n} × {p['name']}", [
            f"{before} → {available(p, day)} available",
            "Cost unknown · no sale" if unknown else f"{rs(cost)} at cost · no sale",
            *(f"{k} expired {expiry}" for k, expiry in expired),
            *used,
        ]
    if t == "receive":
        return receive(s, a, day)
    if t == "payment":
        acc = who(s, a)
        n = money(a.get("amount"))
        check(
            n <= acc["balance"],
            f"Payment exceeds the outstanding {rs(acc['balance'])}.",
        )
        method = a.get("method", "cash")
        check(method in ("cash", "upi"), "Choose cash or UPI.")
        acc["balance"] -= n
        if not acc["balance"]:
            acc.update(due=None, promise=None)
        incoming = acc["kind"] == "customer"
        if incoming:
            s["days"].setdefault(day, daily())["collected"] += n
        return f"{'Collect from' if incoming else 'Pay'} {acc['name']} · {rs(n)}", [
            f"{method.upper()} · {rs(acc['balance'])} remaining",
            "Records a payment only. No money is transferred.",
        ]
    if t == "promise":
        acc = who(s, a)
        due = day_value(a.get("due"), day)
        check(due and acc["balance"], "Choose an outstanding account and a promise date.")
        acc["promise"] = due
        return f"{acc['name']} · promise for {due}", [f"{rs(acc['balance'])} still outstanding"]
    if t == "resolve_credit":
        key = norm(clean(a.get("customer"), "customer", 60))
        check(key in s["creditRequests"], "Choose an open credit request.")
        pending = s["creditRequests"].pop(key)
        return f"Close {pending['name']}’s {rs(pending['amount'])} request", [
            "Balances stay unchanged."
        ]
    if t == "credit_request":
        name = clean(a.get("customer"), "customer", 60)
        if name in s["accounts"]:
            check(s["accounts"][name]["kind"] == "customer", "Select a customer.")
            name = s["accounts"][name]["name"]
        amount = money(a.get("amount"))
        check(
            norm(name) not in s["creditRequests"],
            "There is already an open request for this customer. Resolve it first.",
        )
        s["creditRequests"][norm(name)] = dict(name=name, amount=amount, date=day)
        return f"{name} requested {rs(amount)} credit", [
            "Save the request only. Stock and balances stay unchanged."
        ]
    if t == "request":
        name = clean(a.get("name"))
        n = count(a.get("qty", 1))
        r = s["demand"].setdefault(norm(name), {"name": name, "dates": {}})
        r["dates"][day] = r["dates"].get(day, 0) + n
        return f"Log demand · {name}", [f"{n} unfilled request(s). No sale or stock change."]
    if t in ("watch", "buy"):
        p = product(s, a.get("item"))
        k = p["id"]
        if t == "watch":
            enabled = a.get("enabled")
            check(isinstance(enabled, bool), "Choose whether to keep this item updated.")
            if enabled:
                s["shopping"][k] = dict(watch=True)
            else:
                s["shopping"].pop(k, None)
            return f"{'Watch' if enabled else 'Stop watching'} {p['name']}", [
                "Keep two days of stock on the buying list. No order sent."
                if enabled
                else "Remove this item from the buying list."
            ]
        n = count(a.get("qty"), True)
        if n:
            s["shopping"][k] = dict(watch=False, qty=n)
        else:
            s["shopping"].pop(k, None)
        return f"Buying list · {p['name']}", [
            f"Set to {n} units once. No supplier order sent." if n else "Remove from the list."
        ]
    raise RuleError("Choose a supported shop action.")


TABLES = ("products", "accounts", "shopping", "creditRequests", "demand", "days")


def execute(s, a, day, demo):
    t = validate(a)
    if t == "undo":
        check(s["undo"] and s["history"], "No recent change to undo.")
        restored = []
        for table, entries in s["undo"].items():
            for key, v in sorted(entries.items()):
                if table == "products":
                    if v is None:
                        restored.append(f"Remove {s[table][key]['name']} from Stock.")
                    else:
                        restored.append(
                            f"{v['name']} · restore {available(v, day)} available at {rs(v['price'])} each"
                        )
                if table == "accounts":
                    name = (v or s[table][key])["name"]
                    restored.append(f"{name} · restore {rs(v['balance'] if v else 0)} outstanding")
                if table == "days":
                    restored.append(f"Sales on {key} · restore {rs(v['revenue'] if v else 0)}")
                if v is None:
                    s[table].pop(key, None)
                else:
                    s[table][key] = v
        s["undo"] = None
        s["history"][-1]["undone"] = True
        h = s["history"][-1]
        return "Undo · " + h["title"], restored or ["Restore the previous records."]
    if t == "reset":
        check(demo, "Reset is unavailable for this account.")
        check(
            all(
                o["status"] not in ("paid", "packing", "ready")
                and not (o["status"] == "accepted" and o.get("checkout"))
                and not o.get("verifying")
                and (o.get("refund") or {}).get("status") not in {"pending", "requested", "failed"}
                for o in s.get("orders", {}).values()
            ),
            "Finish payment checks and paid pickups before resetting shop data.",
        )
        revision, applied = s["revision"], s["applied"]
        store_key = s.get("storeKey", "lakshmi")
        s.clear()
        s.update(start(True, day, store_key), revision=revision, applied=applied)
        return "Reset shop data", [
            "Replace your changes with the original records and disconnect all customers. This cannot be undone."
        ]
    before = {k: deepcopy(s[k]) for k in TABLES}
    title, lines = update(s, a, day)
    for key, old in before["products"].items():
        new = s["products"][key]
        if new == old or t == "shared":
            continue
        if "sharedOn" in old and (
            not shared_on(old, day)
            or not available(new, day)
            or any(old[k] != new[k] for k in ("name", "price", "unit", "aliases", "barcode"))
        ):
            new.pop("sharedOn", None)
    s["undo"] = {
        k: {
            i: before[k].get(i)
            for i in before[k].keys() | s[k].keys()
            if before[k].get(i) != s[k].get(i)
        }
        for k in TABLES
    }
    if t in ("sale", "pickup", "receive", "product", "watch"):
        watched = [
            p
            for p in view(s, day)["products"]
            if p["watch"] and (p["id"] in s["undo"]["products"] or p["id"] in s["undo"]["shopping"])
        ]
        lines.extend(f"Buying list · {p['name']} × {p['suggested']}" for p in watched)
    return title, lines
