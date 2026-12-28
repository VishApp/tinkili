"""Shop rules. All stored amounts are integer paise, all dates use Indian time."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import lru_cache
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.shop.forecasting import fit
from app.shop.locations import product_labels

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


def quantity(x, unit, zero=False):
    if type(x) is int:
        return count(x, zero)
    check(type(x) is float and 0 <= x <= 1_000_000 and (zero or x > 0),
          "Enter a valid quantity.")
    if x.is_integer():
        return int(x)
    check(norm(unit) in {"kg", "kilogram", "g", "gram", "litre", "liter", "l", "ml"},
          "Enter a valid number of whole units.")
    check(round(x, 3) == x, "Use at most three decimal places for this quantity.")
    return x


def line_value(paise, qty):
    return int((Decimal(paise) * Decimal(str(qty))).to_integral_value(rounding=ROUND_HALF_UP))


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
    return round(sum(b["qty"] for b in p["batches"]), 3)


def sellable(p, day):
    return round(sum(b["qty"] for b in p["batches"] if not b["expiry"] or b["expiry"] >= day), 3)


def available(p, day):
    return max(0, round(sellable(p, day) - p.get("reserved", 0), 3))


def keys_for(p):
    terms = [p["name"], p["id"], *p["aliases"], p["barcode"], *product_labels(p)]
    return {norm(x) for x in terms if x}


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
        if a["kind"] == kind
        and norm(name) in {norm(a["name"]), norm(a["id"]), *map(norm, a.get("aliases", []))}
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


def start(demo, day, store_key="lakshmi"):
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
        orders={},
        orderArchive={},
        orderRequests={},
    )
    if not demo:
        return s
    s["storeKey"] = store_key
    from app.shop.demo_catalogue import STOCK, hydrate_demo_labels

    for id_, name, unit, price, cost, n, aliases, shelf, days in STOCK[store_key]:
        s["products"][id_] = dict(
            id=id_,
            name=name,
            unit=unit,
            price=price * 100,
            cost=cost * 100,
            aliases=list(aliases),
            barcode="",
            shelf=shelf,
            batches=[batch(n, day_after(day, days), cost * 100)],
            since=day_after(day, -30),
        )
    hydrate_demo_labels(s)
    if store_key != "lakshmi":
        return s
    for who, kind, balance, aliases in [
        ("Asha", "customer", 14000, ["आशा", "ആശ"]),
        ("Ravi", "supplier", 45000, ["रवि", "രവി"]),
    ]:
        s["accounts"][who.lower()] = dict(
            id=who.lower(),
            kind=kind,
            name=who,
            aliases=aliases,
            balance=balance,
            due=day_after(day, 2),
            promise=None,
        )
    for i in range(1, 31):
        d = daily()
        d["units"] = {"milk": 12, "bread": 5, "rice": 2, "eggs": 6, "biscuits": 3}
        # A weekly cycle keeps the sample totals stable but gives the backtest real variation.
        for j, key in enumerate(d["units"]):
            cycle = (0, 0, 0, 1, -1, 1, -1) if j % 2 else (0, 0, 0, -1, 1, 0, 0)
            d["units"][key] += cycle[i % 7]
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


def discard_expired(p, n, today):
    """Remove up to n units from expired batches, oldest first. Returns cost, unknown, used."""
    cost, unknown, used = Decimal(0), 0, []
    for b in sorted(p["batches"], key=lambda b: b["expiry"] or "9999-12-31"):
        if not n or not b["expiry"] or b["expiry"] >= today:
            continue
        k = min(n, b["qty"])
        n = round(n - k, 3)
        b["qty"] = round(b["qty"] - k, 3)
        if b["cost"] is None:
            unknown = round(unknown + k, 3)
        else:
            cost += Decimal(str(k)) * b["cost"]
        used.append((k, b["expiry"]))
    p["batches"] = [b for b in p["batches"] if b["qty"]]
    return line_value(cost, 1), unknown, used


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
        n = round(n - k, 3)
        b["qty"] = round(b["qty"] - k, 3)
        if b["cost"] is None:
            unknown = round(unknown + k, 3)
        else:
            cost += Decimal(str(k)) * b["cost"]
        if k and b["expiry"]:
            used.append(f"{k} exp. {b['expiry']}")
    p["batches"] = [b for b in p["batches"] if b["qty"]]
    if not sellable(p, today):
        p["outOn"] = today
    return line_value(cost, 1), unknown, used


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


@lru_cache(maxsize=16)
def _history_dates(today):
    return tuple(day_after(today, -i) for i in range(30, 0, -1))


def estimate(s, p, today, span, *, lead=0):
    series = [
        s["days"][dt]["units"].get(p["id"], 0)
        if dt in s["days"] and observed(p, dt)
        else None
        for dt in _history_dates(today)
    ]
    return fit(series, span, lead=lead)


def forecast(s, p, today, span):
    result = estimate(s, p, today, span)
    return result.days, result.sold, result.target


def horizon(s, p, today):
    want, reason, _ = outlook(s, p, today)
    return want, reason


def outlook(s, p, today):
    days, sold, target = forecast(s, p, today, 2)
    if target is None:
        return 0, "Wait for a full day of in-stock sales before estimating demand.", {}
    rate = f"{sold / days:.2f}".rstrip("0").rstrip(".")
    have = available(p, today)
    return (
        max(0, target - have),
        f"{sold} sold in {days} full days · {rate}/day. Two days need {target}. {have} available.",
        dict(sold=sold, days=days, rate=rate, need=target, have=have),
    )


def report(s, day, period):
    from app.reports.windows import bounds

    day, days = bounds(day, period)
    begin = day_after(day, 1 - days)
    ds = [d for k, d in s["days"].items() if begin <= k <= day]
    result = {
        k: rupees(sum(d[k] for d in ds))
        for k in ("revenue", "profit", "cash", "upi", "credit", "collected")
    }
    result.update(
        sales=sum(d["sales"] for d in ds),
        pickups=sum(d.get("pickups", 0) for d in ds),
        pickupRevenue=rupees(sum(d.get("pickupRevenue", 0) for d in ds)),
        online=rupees(sum(d.get("online", 0) for d in ds)),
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


def recent_requests(r, day, span=7):
    start = day_after(day, 1 - span)
    return sum(n for dt, n in r["dates"].items() if start <= dt <= day)


def shared_on(p, day):
    when = p.get("sharedOn")
    if when and day_after(day, -6) <= when <= day and available(p, day):
        return when


def requested_item(s, ref, day):
    p = product(s, ref)
    check(
        shared_on(p, day)
        or any(recent_requests(s["demand"][key], day) for key in keys_for(p) if key in s["demand"]),
        "Choose a recently requested pack.",
    )
    check(available(p, day), "This pack is out of stock. Check stock before sharing.")
    return p


def demand_by_pack(s, day, span=7):
    packs = {key: p for p in s["products"].values() for key in keys_for(p)}
    grouped = {}
    for key, r in s["demand"].items():
        p = packs.get(key)
        shared = shared_on(p, day) if p else None
        n = recent_requests(r, day, span)
        if not (n or shared):
            continue
        label = p["name"] if p else r["name"]
        entry = grouped.setdefault(
            norm(label),
            dict(name=label, count=0, last="", item=p["id"] if p else None, sharedOn=shared),
        )
        entry["count"] += n
        entry["last"] = max(entry["last"], max(r["dates"]))
    return list(grouped.values())


def view(s, day):
    products, buy, insights = [], [], []
    reports = {k: report(s, day, k) for k in ("day", "week", "month")}
    for k, p in s["products"].items():
        stock = available(p, day)
        want, reason, facts = outlook(s, p, day)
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
                **({"labels": labels} if (labels := product_labels(p)) else {}),
                "price": rupees(p["price"]),
                "photo": p.get("photo"),
                "cost": rupees(p["cost"] or 0),
                "costKnown": p["cost"] is not None,
                "qty": stock,
                "expired": total(p) - sellable(p, day),
                "reserved": p.get("reserved", 0),
                "suggested": want,
                "reason": reason,
                "facts": facts,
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
                    facts=dict(facts, item=p["name"]),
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
                        facts=dict(
                            item=p["name"],
                            qty=b["qty"],
                            date=b["expiry"],
                            shelf=p["shelf"] or "",
                            expired=expired,
                        ),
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
                cost = (
                    rs(sum(line_value(b["cost"] or 0, b["qty"]) for b in p["batches"]))
                    if all(b["cost"] is not None for b in p["batches"])
                    else ""
                )
                value = cost + " at cost." if cost else "Cost unknown."
                insights.append(
                    dict(
                        id=k,
                        kind="slow",
                        title=f"{p['name']} is moving slowly",
                        reason=f"{n} sold in 14 full days. {available(p, day)} left. {value}",
                        facts=dict(item=p["name"], sold=n, left=available(p, day), cost=cost),
                        qty=0,
                    )
                )
    requests = demand_by_pack(s, day)
    for r in requests:
        p = s["products"].get(r["item"])
        if r["count"] >= 3 and not (p and available(p, day)):
            insights.append(
                dict(
                    id=norm(r["name"]),
                    kind="demand",
                    title=f"Customers asked for {r['name']}",
                    reason=f"{r['count']} recorded requests in 7 days. Consider a small trial.",
                    facts=dict(item=r["name"], count=r["count"]),
                    qty=r["count"],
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
                    facts=dict(name=a["name"], amount=rs(a["balance"]), kind=a["kind"], date=due),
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
