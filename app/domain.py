"""Shop rules. All stored amounts are integer paise, all dates use Indian time."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from math import ceil
from uuid import uuid4
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


class RuleError(ValueError):
    pass


def check(condition, message):
    if not condition:
        raise RuleError(message)


def clean(x, label="name", limit=90):
    check(isinstance(x, str), f"Enter a valid {label}.")
    x = unicodedata.normalize("NFC", " ".join(x.split()))
    check(
        0 < len(x) <= limit and not re.search(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", x),
        f"Check the {label}.",
    )
    return x


def norm(x):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", x).casefold())


def money(value, zero=False):
    check(type(value) in (int, float), "Enter the amount as a number.")
    try:
        x = Decimal(str(value))
        valid = x.is_finite() and 0 <= x <= 10_000_000 and x * 100 == (x * 100).to_integral_value()
    except (InvalidOperation, TypeError, OverflowError, ValueError):
        valid = False
    check(
        valid and (zero or x > 0),
        "Enter a valid rupee amount with up to two decimal places.",
    )
    return int(x * 100)


def count(x, zero=False):
    check(
        type(x) is int and (0 if zero else 1) <= x <= 1_000_000,
        "Enter a valid number of whole units.",
    )
    return x


def rupees(n):
    return n // 100 if n % 100 == 0 else n / 100


def rs(n):
    return "₹" + (f"{n // 100:,}" if n % 100 == 0 else f"{n / 100:,.2f}")


def day_after(day, n):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def day_value(value, today):
    if value is None or value == "":
        return None
    try:
        d = date.fromisoformat(value).isoformat()
    except (ValueError, TypeError):
        raise RuleError("Enter a date in YYYY-MM-DD format.") from None
    check(d == value and d >= today, "Use today or a future date.")
    return d


def total(p):
    return sum(b["qty"] for b in p["batches"])


def available(p, day):
    return sum(b["qty"] for b in p["batches"] if not b["expiry"] or b["expiry"] >= day)


def keys_for(p):
    return {norm(x) for x in [p["name"], p["id"], *p["aliases"], p["barcode"]] if x}


def product(s, ref):
    key = norm(clean(ref, "item"))
    matches = [p for p in s["products"].values() if key in keys_for(p)]
    check(
        len(matches) == 1,
        f"Which item is “{ref}”? Choose the exact pack or add it in Stock.",
    )
    return matches[0]


def account(s, kind, ref, create=False):
    name = clean(ref, kind, 60)
    match = [
        a
        for a in s["accounts"].values()
        if a["kind"] == kind and norm(name) in {norm(a["name"]), norm(a["id"])}
    ]
    if len(match) == 1:
        return match[0]
    check(create and not match, f"Choose a {kind} with an existing account.")
    a = dict(id=uuid4().hex, kind=kind, name=name, balance=0, due=None, promise=None)
    s["accounts"][a["id"]] = a
    return a


def batch(n, expiry, cost):
    return {"qty": n, "expiry": expiry, "cost": cost}


def daily():
    return dict(
        revenue=0,
        profit=0,
        unknown=0,
        cash=0,
        upi=0,
        credit=0,
        collected=0,
        sales=0,
        units={},
        margins={},
    )


def start(demo, day):
    s = dict(
        revision=0,
        products={},
        accounts={},
        demand={},
        shopping={},
        creditRequests={},
        days={},
        history=[],
        pending={},
        applied=[],
        undo=None,
    )
    if not demo:
        return s
    for id_, name, unit, price, cost, n, aliases, shelf, days in [
        (
            "milk",
            "Milk",
            "pack",
            28,
            25,
            9,
            ["blue milk", "milk 500ml", "doodh", "Milma 500 ml"],
            "B2",
            3,
        ),
        ("bread", "Bread", "loaf", 40, 29, 6, ["white bread"], "B1", 2),
        ("eggs", "Eggs", "piece", 7, 5, 30, ["egg"], "C1", 10),
        ("rice", "Rice", "kg", 60, 52, 35, [], "A1", 90),
        ("tea", "Tea", "box", 120, 95, 8, [], "A2", 120),
        ("oil", "Coconut oil 500ml", "bottle", 110, 90, 6, [], "C2", 150),
        ("biscuits", "Biscuits", "pack", 10, 8, 25, ["biscuit"], "D1", 50),
    ]:
        s["products"][id_] = dict(
            id=id_,
            name=name,
            unit=unit,
            price=price * 100,
            cost=cost * 100,
            aliases=aliases,
            barcode="",
            shelf=shelf,
            batches=[batch(n, day_after(day, days), cost * 100)],
            since=day_after(day, -30),
        )
    for who, kind, balance in [
        ("Asha", "customer", 14000),
        ("Ravi", "supplier", 45000),
    ]:
        s["accounts"][who.lower()] = dict(
            id=who.lower(),
            kind=kind,
            name=who,
            balance=balance,
            due=day_after(day, 2),
            promise=None,
        )
    for i in range(1, 31):
        d = daily()
        d["units"] = {"milk": 12, "bread": 5, "rice": 2, "eggs": 6, "biscuits": 3}
        for k, n in d["units"].items():
            p = s["products"][k]
            d["revenue"] += p["price"] * n
            d["margins"][k] = (p["price"] - p["cost"]) * n
        d.update(cash=d["revenue"], sales=12, profit=sum(d["margins"].values()))
        s["days"][day_after(day, -i)] = d
    s["demand"]["coconutoil1l"] = {
        "name": "Coconut oil 1L",
        "dates": {day_after(day, -i): 1 for i in range(1, 6)},
    }
    return s


def take(p, n, today):
    check(
        n <= available(p, today),
        f"Only {available(p, today)} sellable units of {p['name']} remain. Check the quantity or receive stock.",
    )
    cost, unknown, used = 0, 0, []
    for b in sorted(p["batches"], key=lambda b: b["expiry"] or "9999-12-31"):
        if not n:
            break
        if b["expiry"] and b["expiry"] < today:
            continue
        k = min(n, b["qty"])
        n -= k
        b["qty"] -= k
        if b["cost"] is None:
            unknown += k
        else:
            cost += k * b["cost"]
        if k and b["expiry"]:
            used.append(f"{k} exp. {b['expiry']}")
    p["batches"] = [b for b in p["batches"] if b["qty"]]
    if not available(p, today):
        p["outOn"] = today
    return cost, unknown, used


def out_on(p):
    if p.get("outOn"):
        return p["outOn"]
    if p["batches"] and all(b["expiry"] for b in p["batches"]):
        last = max(b["expiry"] for b in p["batches"])
        return day_after(last, 1) if last != "9999-12-31" else None


def observed(p, dt):
    begin = p.get("firstFull", p["since"])
    end = out_on(p)
    return bool(begin and begin <= dt and (not end or dt < end) and dt not in p.get("gaps", []))


def horizon(s, p, today):
    dates = [day_after(today, -i) for i in range(1, 8) if observed(p, day_after(today, -i))]
    days = len(dates)
    if days <= 0:
        return 0, "Wait for a full day of in-stock sales before estimating demand."
    sold = sum(s["days"].get(dt, {}).get("units", {}).get(p["id"], 0) for dt in dates)
    rate = sold / days
    have = available(p, today)
    target = ceil(2 * rate)
    return max(0, target - have), f"{sold} sold in {days} full days · {rate:.2f}".rstrip(
        "0"
    ).rstrip(".") + f"/day. Two days need {target}. {have} available."


def report(s, day, period):
    days = {"day": 1, "week": 7, "month": 30}[period]
    begin = day_after(day, 1 - days)
    ds = [d for k, d in s["days"].items() if begin <= k <= day]
    result = {
        k: rupees(sum(d[k] for d in ds))
        for k in ("revenue", "profit", "cash", "upi", "credit", "collected")
    }
    result.update(
        sales=sum(d["sales"] for d in ds),
        profitKnown=not any(d["unknown"] for d in ds),
        start=begin,
        end=day,
    )
    ranks, slow = [], []
    for p in s["products"].values():
        n = sum(d["units"].get(p["id"], 0) for d in ds)
        item = dict(
            name=p["name"],
            qty=n,
            profit=rupees(sum(d["margins"].get(p["id"], 0) for d in ds)),
        )
        if n:
            ranks.append(item)
        if (
            available(p, day)
            and n * 7 <= days
            and all(observed(p, day_after(day, -j)) for j in range(days))
        ):
            slow.append(item)
    result["top"] = sorted(ranks, key=lambda x: -x["qty"])
    result["slow"] = sorted(slow, key=lambda x: x["qty"])
    return result


def view(s, day):
    products, buy, insights, requests = [], [], [], []
    reports = {k: report(s, day, k) for k in ("day", "week", "month")}
    for k, p in s["products"].items():
        stock = available(p, day)
        want, reason = horizon(s, p, day)
        rule = s["shopping"].get(k, {})
        watch = rule.get("watch", False)
        qty = want if watch else rule.get("qty", 0)
        if qty:
            buy.append(dict(id=k, name=p["name"], qty=qty, watch=watch))
        products.append(
            {
                **{
                    field: p[field]
                    for field in ("id", "name", "unit", "aliases", "barcode", "shelf")
                },
                "price": rupees(p["price"]),
                "cost": rupees(p["cost"] or 0),
                "costKnown": p["cost"] is not None,
                "qty": stock,
                "expired": total(p) - stock,
                "suggested": want,
                "reason": reason,
                "watch": watch,
                "batches": [dict(qty=b["qty"], expiry=b["expiry"]) for b in p["batches"]],
            }
        )
        if want or not stock:
            insights.append(
                dict(
                    id=k,
                    kind="restock" if stock else "out",
                    title=f"{p['name']} may run out soon"
                    if stock
                    else f"{p['name']} is out of stock",
                    reason=reason,
                    qty=want,
                )
            )
    for k, p in s["products"].items():
        for b in p["batches"]:
            if b["expiry"] and b["expiry"] <= day_after(day, 3):
                expired = b["expiry"] < day
                insights.append(
                    dict(
                        id=k,
                        kind="expiry",
                        title=f"{p['name']} " + ("has expired" if expired else "expires soon"),
                        reason=f"{b['qty']} × {p['name']} · {b['expiry']} · {p['shelf'] or 'No shelf'}"
                        + (" · excluded from sales" if expired else ""),
                        qty=b["qty"],
                    )
                )
        if available(p, day) and all(observed(p, day_after(day, -j)) for j in range(1, 15)):
            n = sum(
                d["units"].get(k, 0)
                for dt, d in s["days"].items()
                if day_after(day, -14) <= dt < day
            )
            if n <= 2:
                value = (
                    rs(sum((b["cost"] or 0) * b["qty"] for b in p["batches"])) + " at cost."
                    if all(b["cost"] is not None for b in p["batches"])
                    else "Cost unknown."
                )
                insights.append(
                    dict(
                        id=k,
                        kind="slow",
                        title=f"{p['name']} is moving slowly",
                        reason=f"{n} sold in 14 full days. {available(p, day)} left. {value}",
                        qty=0,
                    )
                )
    for k, r in s["demand"].items():
        n = sum(n for dt, n in r["dates"].items() if day_after(day, -6) <= dt <= day)
        if n:
            requests.append(dict(name=r["name"], count=n, last=max(r["dates"])))
            if n >= 3:
                insights.append(
                    dict(
                        id=k,
                        kind="demand",
                        title=f"Customers asked for {r['name']}",
                        reason=f"{n} recorded requests in 7 days. Consider a small trial.",
                        qty=n,
                    )
                )
    accounts = []
    for a in s["accounts"].values():
        accounts.append({**a, "balance": rupees(a["balance"])})
        due = a["promise"] or a["due"]
        if a["balance"] and due and due <= day:
            insights.append(
                dict(
                    id=a["id"],
                    kind="unpaid",
                    title=f"{a['name']} · {rs(a['balance'])} due",
                    reason=f"{a['kind'].title()} · {due}",
                    qty=0,
                )
            )
    return dict(
        revision=s["revision"],
        today=day,
        products=products,
        accounts=accounts,
        requests=requests,
        buy=buy,
        insights=insights,
        reports=reports,
        creditRequests=[{**c, "amount": rupees(c["amount"])} for c in s["creditRequests"].values()],
        history=s["history"][-60:][::-1],
        canUndo=s["undo"] is not None,
    )
