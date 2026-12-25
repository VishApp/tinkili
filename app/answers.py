from .domain import account, check, money, product, rs, view


def answer(s, a, day):
    v = view(s, day)
    period = a.get("period", "day")
    check(period in ("day", "week", "month"), "Choose today, 7 days or 30 days.")
    r = v["reports"][period]
    t = a.get("topic", "help")
    check(isinstance(t, str), "Choose a shop question.")
    p = product(s, a["item"]) if a.get("item") else None
    products = [x for x in v["products"] if not p or p["id"] == x["id"]]
    tab = "stock"
    label = {"day": "Today", "week": "Last 7 days", "month": "Last 30 days"}[period]
    if t in ("stock", "price"):
        title = "Available stock" if t == "stock" else "Selling prices"
        lines = [
            f"{x['name']} · {x['qty']} available · {rs(money(x['price']))}/{x['unit']}"
            + (f" · {x['shelf']}" if x["shelf"] else "")
            for x in products
        ]
    elif t == "expiry":
        title = "Expiry by batch"
        lines = [
            f"{b['expiry']} · {x['name']} × {b['qty']}"
            + (" · expired" if b["expiry"] < day else "")
            for x in products
            for b in x["batches"]
            if b["expiry"]
        ]
        lines.sort()
    elif t == "restock":
        title = "Buy for the next two days"
        lines = [
            f"{x['name']} × {x['suggested']} · {x['reason']}"
            for x in products
            if x["suggested"] or p
        ]
    elif t == "list":
        title = "Buying list"
        lines = [
            f"{x['name']} × {x['qty']}" + (" · watching" if x["watch"] else "") for x in v["buy"]
        ]
    elif t == "requests":
        title = "Unfilled requests · 7 days"
        lines = [f"{x['name']} · {x['count']} requests" for x in v["requests"]]
    elif t == "credit":
        title, tab = "Outstanding balances", "credit"
        accounts = s["accounts"].values()
        if a.get("customer") or a.get("supplier"):
            role = "customer" if a.get("customer") else "supplier"
            accounts = [account(s, role, a[role])]
        lines = [
            f"{x['name']} · {rs(x['balance'])} "
            + ("owed to you" if x["kind"] == "customer" else "you owe")
            + (" · due " + x["due"] if x["due"] else "")
            for x in accounts
        ]
        if not a.get("supplier") and not a.get("customer"):
            lines.extend(
                f"{x['name']} requested {rs(x['amount'])} · pending"
                for x in s["creditRequests"].values()
            )
    elif t in ("top", "slow"):
        title, tab = (
            label + (" · top sellers" if t == "top" else " · slow sellers"),
            "today",
        )
        lines = [f"{x['name']} · {x['qty']} sold" for x in r[t]]
    elif t in ("profit", "revenue", "today"):
        title, tab = label + " · " + str(r["sales"]) + " bills", "today"
        lines = [
            f"Sales · ₹{r['revenue']}",
            f"Gross profit · ₹{r['profit']}"
            + (" (known costs only)" if not r["profitKnown"] else ""),
            f"Cash ₹{r['cash']} · UPI ₹{r['upi']} · Credit ₹{r['credit']}",
            f"Old credit collected · ₹{r['collected']}",
        ]
        if t == "profit" and r["profitKnown"] and r["top"]:
            lines += [
                f"{x['name']} · ₹{x['profit']} profit"
                for x in sorted(r["top"], key=lambda i: -i["profit"])[:5]
            ]
    else:
        title, tab = "Try a shop command", "bill"
        lines = [
            "2 milk, 1 bread",
            "Asha paid ₹60 by UPI",
            "What should I restock?",
            "Show this week’s profit",
        ]
    return dict(
        kind="answer",
        title=title,
        lines=lines[:40] or ["No matching records yet."],
        tab=tab,
        period=period,
    )
