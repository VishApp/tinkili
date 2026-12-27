"""Order transitions, reservations, prices and handover. No network or storage I/O."""

import secrets
from datetime import datetime, timedelta

from app.shop.domain import available, day_after, rs, sellable
from app.shop.locations import store_name
from app.shop.transactions import sale


class OrderError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status


HOLD = timedelta(minutes=15)
PIN_TRIES = 5
MERCHANT_ACTIONS = {"accept", "decline", "pack", "ready", "complete"}
TERMINAL = {"cancelled", "declined", "expired", "completed"}


def touch(s, *, affected=(), completed=False):
    affected = set(affected)
    previous = s["revision"]
    s["revision"] += 1
    # An old product snapshot could undo a reservation. Pickup also appends history.
    undo = s.get("undo") or {}
    if completed or affected.intersection(undo.get("products", {})):
        s["undo"] = None
    for uid, row in list(s["pending"].items()):
        action = row["action"]
        items = {action.get("item"), *(line["item"] for line in action.get("items", []))}
        if (
            row["revision"] != previous
            or action["type"] == "reset"
            or (action["type"] == "undo" and not s.get("undo"))
            or affected.intersection(items)
        ):
            del s["pending"][uid]
        else:
            row["revision"] = s["revision"]


def item_ids(order):
    return {line["item"] for line in order["items"]}


def reserve(s, order, delta):
    for row in order["items"]:
        p = s["products"][row["item"]]
        p["reserved"] = p.get("reserved", 0) + delta * row["qty"]


def expire(s, now):
    for order in s.get("orders", {}).values():
        if order.get("verifying") and order["verifying"]["until"] <= now.timestamp():
            order.pop("verifying")
        if order["status"] not in {"requested", "accepted"} or order.get("verifying"):
            continue
        if order.get("checkout"):
            # A checkout can capture even when the original browser loses its connection.
            continue
        if datetime.fromisoformat(order["expiresAt"]) <= now:
            affected = item_ids(order) if order["status"] == "accepted" else ()
            if affected:
                reserve(s, order, -1)
            order.update(status="expired", expiresAt=None)
            touch(s, affected=affected)


def require_status(order, *expected):
    if order["status"] not in expected:
        raise OrderError(409, "This order has moved on. Refresh to see its status.")
    if order.get("refund"):
        raise OrderError(409, "A refund has been requested. Check its status first.")
    if order.get("verifying"):
        raise OrderError(409, "Checking payment. Refresh in a moment.")


def hold_until(now):
    return (now + HOLD).isoformat(timespec="seconds")


def pickup_stock(product, now):
    # A paid reservation must outlive the 24-hour demo even when pickup crosses midnight.
    return int(available(product, day_after(now.date().isoformat(), 1)))


def quote_items(s, items, now):
    seen, rows = set(), []
    for item in items:
        key, qty = item["item"], item["qty"]
        if key in seen or key not in s["products"]:
            raise OrderError(422, "Select each listed product only once.")
        seen.add(key)
        p = s["products"][key]
        if pickup_stock(p, now) < qty:
            raise OrderError(
                409, f"Only {pickup_stock(p, now)} units of {p['name']} available for pickup."
            )
        rows.append(dict(item=key, name=p["name"], unit=p["unit"], price=p["price"], qty=qty))
    return {"items": rows, "total": sum(row["price"] * row["qty"] for row in rows)}


def locked(order, now):
    return order.get("lockUntil") and datetime.fromisoformat(order["lockUntil"]) > now


def mark_paid(order, payment):
    order.update(
        status="paid", expiresAt=None, payment=payment, pin=f"{secrets.randbelow(10000):04d}"
    )


def _complete(s, order, pin, now):
    require_status(order, "ready")
    if pin is None:
        raise OrderError(422, "Enter the shopper’s four-digit pickup PIN.")
    if locked(order, now):
        raise OrderError(429, "Too many attempts. Wait five minutes before trying again.")
    if not secrets.compare_digest(order["pin"], pin):
        order["failures"] = order.get("failures", 0) + 1
        attempts = PIN_TRIES - order["failures"]
        if not attempts:
            order.update(failures=0, lockUntil=(now + timedelta(minutes=5)).isoformat())
            return "Incorrect pickup PIN. Try again in five minutes."
        return f"Incorrect pickup PIN. {attempts} attempts left."
    day = now.date().isoformat()
    for row in order["items"]:
        p = s["products"].get(row["item"])
        if not p or sellable(p, day) < row["qty"]:
            # Never hand over expired or missing goods as a sale.
            raise OrderError(
                409,
                f"{row['name']} reserved for this order is no longer sellable. "
                "Cancel and refund the order instead.",
            )
    reserve(s, order, -1)
    prices = {row["item"]: row["price"] for row in order["items"]}
    items = [{"item": row["item"], "qty": row["qty"]} for row in order["items"]]
    _, lines = sale(s, {"items": items}, day, online_prices=prices)
    order.update(status="completed", completedAt=now.isoformat(timespec="seconds"))
    order.pop("pin")
    s["history"].append(
        dict(
            time=order["completedAt"],
            title=f"Pickup · {order.get('customer', 'Guest')} · {rs(order['total'])}",
            lines=[*lines, store_name(s) + " · " + order["id"][-6:]],
            undone=False,
        )
    )
    s["history"] = s["history"][-100:]


def advance(s, order, action, pin, now, *, allow_simulation):
    if pin is not None and action != "complete":
        raise OrderError(422, "Enter the pickup PIN only at handover.")
    if action == "accept":
        require_status(order, "requested")
        if quote_items(s, order["items"], now)["items"] != order["items"]:
            raise OrderError(409, "The product or price changed. Decline and request a new order.")
        reserve(s, order, 1)
        order.update(status="accepted", expiresAt=hold_until(now))
    elif action in {"decline", "cancel"}:
        require_status(order, *("requested", "accepted") if action == "cancel" else ("requested",))
        if order.get("checkout"):
            raise OrderError(409, "Check payment before releasing this reservation.")
        if order["status"] == "accepted":
            reserve(s, order, -1)
        order.update(status="declined" if action == "decline" else "cancelled", expiresAt=None)
    elif action == "pay":
        if not allow_simulation or order.get("checkout"):
            raise OrderError(403, "Use Razorpay Test to pay for this order.")
        require_status(order, "accepted")
        mark_paid(order, "demo")
    elif action == "pack":
        require_status(order, "paid")
        order["status"] = "packing"
    elif action == "ready":
        require_status(order, "packing")
        order.update(status="ready", readyAt=now.isoformat(timespec="seconds"))
    elif action == "complete":
        return _complete(s, order, pin, now)
