"""Preview and commit use precisely the same transaction rules."""

from copy import deepcopy
from uuid import uuid4

from .domain import (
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
    keys_for,
    money,
    norm,
    out_on,
    product,
    rs,
    start,
    take,
    view,
)

FIELDS = {
    "sale": "items customer method paid due",
    "change": "items",
    "product": "item name price cost qty unit aliases barcode shelf expiry",
    "receive": "item qty cost expiry supplier paid due",
    "payment": "customer supplier amount method",
    "request": "name qty",
    "credit_request": "customer amount",
    "resolve_credit": "customer",
    "promise": "customer supplier due",
    "watch": "item enabled",
    "buy": "item qty",
    "undo": "",
    "reset": "",
    "query": "topic period item customer supplier",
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
        n = count(row["qty"], change)
        if change:
            check(p["id"] not in result, "Enter one correction per item.")
        result[p["id"]] = count(result.get(p["id"], 0) + n, change)
    return result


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
            current[k] = count(current.get(k, 0) + n)
    check(any(current.values()), "Use Cancel to clear this bill.")
    if draft and a.get("customer") and draft.get("customer"):
        check(
            norm(clean(a["customer"])) == norm(clean(draft["customer"])),
            "Start another bill for a different customer.",
        )
    return {
        **base,
        **a,
        "type": "sale",
        "items": [{"item": k, "qty": v} for k, v in current.items() if v],
    }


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


def sale(s, a, day):
    d = s["days"].setdefault(day, daily())
    amount = 0
    lines = []
    for k, n in items(s, a).items():
        p = s["products"][k]
        value = p["price"] * n
        amount += value
        cost, missing, used = take(p, n, day)
        d["unknown"] += missing
        margin = (n - missing) * p["price"] - cost
        d["profit"] += margin
        d["units"][k] = d["units"].get(k, 0) + n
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
    if paid:
        d[method] += paid
        lines.append(f"{method.upper() if method == 'upi' else 'Cash'} · {rs(paid)}")
    if balance:
        check(a.get("customer"), "Who owes the balance? Add a customer before continuing.")
        acc = account(s, "customer", a["customer"], True)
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
        if not available(p, day):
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
            b["qty"] += n
        else:
            p["batches"].append(batch(n, expiry, p["cost"]))
        check(available(p, day) <= 1_000_000, "Check the stock count.")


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
    qty = count(a["qty"], True) if "qty" in a else before
    expiry = day_value(a.get("expiry"), day)
    if expiry and qty <= before:
        check(
            qty == before and qty and len(p["batches"]) == 1,
            "Select a single batch or add stock with its expiry.",
        )
        p["batches"][0]["expiry"] = expiry
    if qty < before:
        take(p, before - qty, day)
    else:
        replenish(p, qty - before, expiry, day)
    check(new or p != old, "This item already has those details.")
    s["products"][p["id"]] = p
    lines = [
        f"{rs(p['price'])} per {p['unit']} · {before} → {qty} available",
        "Cost " + (rs(p["cost"]) if p["cost"] is not None else "unknown"),
    ]
    if not new and old["name"] != p["name"]:
        lines.append(f"Rename {old['name']} → {p['name']}")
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
    n = count(a.get("qty"))
    expiry = day_value(a.get("expiry"), day)
    before = available(p, day)
    if "cost" in a:
        p["cost"] = money(a["cost"], True)
    replenish(p, n, expiry, day)
    lines = [f"{before} → {before + n} available"]
    if expiry:
        lines.append("Expiry · " + expiry)
    if p["cost"] is not None:
        value = p["cost"] * n
        paid = money(a["paid"], True) if "paid" in a else value
        check(paid <= value, "Payment exceeds this delivery.")
        lines.append(f"{rs(p['cost'])} each · {rs(value)} total · {rs(paid)} paid")
        if paid < value:
            check(a.get("supplier"), "Add a supplier for the unpaid amount.")
            acc = account(s, "supplier", a["supplier"], True)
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
    k = p["id"]
    rule = s["shopping"].get(k)
    if rule and not rule["watch"]:
        rule["qty"] = max(0, rule["qty"] - n)
    return f"Receive {n} × {p['name']}", lines


def update(s, a, day):
    t = validate(a)
    if t == "sale":
        return sale(s, a, day)
    if t == "product":
        return edit_product(s, a, day)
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
        check(demo, "Reset is only available in the sample shop.")
        s.update(start(True, day), revision=s["revision"], applied=s["applied"])
        return "Reset sample shop", [
            "Replace all demo changes with the original sample records. This cannot be undone."
        ]
    before = {k: deepcopy(s[k]) for k in TABLES}
    title, lines = update(s, a, day)
    s["undo"] = {
        k: {
            i: before[k].get(i)
            for i in before[k].keys() | s[k].keys()
            if before[k].get(i) != s[k].get(i)
        }
        for k in TABLES
    }
    if t in ("sale", "receive", "product", "watch"):
        watched = [
            p
            for p in view(s, day)["products"]
            if p["watch"] and (p["id"] in s["undo"]["products"] or p["id"] in s["undo"]["shopping"])
        ]
        lines.extend(f"Buying list · {p['name']} × {p['suggested']}" for p in watched)
    return title, lines
