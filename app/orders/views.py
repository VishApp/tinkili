"""Build role-specific projections without exposing a shopper’s PIN to the owner."""

from datetime import datetime, timedelta

from app.platform import auth, invites
from app.shop.domain import rupees
from app.shop.locations import product_labels, store_name

from . import access, checkout, lifecycle
from .lifecycle import CUSTOMER, PIN_TRIES


def can_simulate():
    return auth.config()["mode"] == "local" and not checkout.enabled()


def customer_name(s, user):
    return s["buyers"][invites.digest(user.uid)] if user.role == "shopper" else CUSTOMER


def amounts(order):
    return {
        "items": [{**row, "price": rupees(row["price"])} for row in order["items"]],
        "total": rupees(order["total"]),
    }


def _public(order, view, now):
    result = {k: order[k] for k in ("id", "status", "createdAt", "expiresAt")}
    result.update(amounts(order), customer=order.get("customer", CUSTOMER))
    if lifecycle.locked(order, now):
        result.update(attemptsLeft=0, lockUntil=order["lockUntil"])
    else:
        result["attemptsLeft"] = PIN_TRIES - order.get("failures", 0)
    if order["status"] == "accepted" and order.get("checkout"):
        result["paymentPending"] = True
        result["canResume"] = datetime.fromisoformat(order["expiresAt"]) > now + timedelta(
            minutes=6
        )
    if view == "shopper" and order["status"] in {"paid", "packing", "ready"}:
        result["pin"] = order["pin"]
    if view == "shopper" and order.get("payment", "").startswith("pay_"):
        result["paymentId"] = order["payment"]
    return result


def public_products(s, now):
    return [
        dict(
            id=p["id"],
            name=p["name"],
            unit=p["unit"],
            price=rupees(p["price"]),
            qty=lifecycle.pickup_stock(p, now),
            **({"labels": labels} if (labels := product_labels(p)) else {}),
            **({"photo": p["photo"]} if p.get("photo") else {}),
        )
        for p in s["products"].values()
    ]


def board(s, now, view, user):
    products = public_products(s, now)
    session = access.session_id(user)
    return dict(
        sessionId=session,
        revision=s["revision"],
        store=store_name(s),
        storeKey=s.get("storeKey", "lakshmi"),
        customer=customer_name(s, user),
        products=products,
        checkoutEnabled=checkout.enabled(),
        canSimulate=can_simulate(),
        orders=[
            _public(order, view, now)
            for order in reversed(s["orders"].values())
            if view == "merchant" or access.owns(order, user)
        ],
    )
