"""Private demo ordering. Storage transactions may replay, so gateway I/O stays outside them."""

import hashlib
import json
import secrets
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import auth, checkout, invites
from .domain import RuleError, available, day_after, rs, rupees, start
from .locations import store_name
from .transactions import sale

router = APIRouter(prefix="/api/orders")
HOLD = timedelta(minutes=15)
PIN_TRIES = 5
CUSTOMER = "Asha"
MERCHANT_ACTIONS = {"accept", "decline", "pack", "ready", "complete"}
TERMINAL = {"cancelled", "declined", "expired", "completed"}


def _demo(user: Annotated[auth.Principal, Depends(auth.identify)]):
    if (
        not user.demo
        or user.role not in {"judge", "shopper"}
        or not user.shop_id.startswith("demo-")
    ):
        raise HTTPException(403, "Pickup orders are unavailable for this shop.")
    return user


User = Annotated[auth.Principal, Depends(_demo)]


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Line(Strict):
    item: str = Field(min_length=1, max_length=90)
    qty: int = Field(ge=1, le=1_000_000)


class Basket(Strict):
    revision: int = Field(ge=0)
    items: list[Line] = Field(min_length=1, max_length=25)


class Mutation(Strict):
    revision: int = Field(ge=0)
    requestId: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,80}$")


class Create(Basket, Mutation):
    pass


class Step(Mutation):
    pin: str | None = Field(None, pattern=r"^[0-9]{4}$")


class Verify(Mutation):
    razorpay_order_id: str = Field(pattern=r"^order_[a-zA-Z0-9]{1,64}$")
    razorpay_payment_id: str = Field(pattern=r"^pay_[a-zA-Z0-9]{1,64}$")
    razorpay_signature: str = Field(pattern=r"^[a-fA-F0-9]{64}$")


def _guard(view, user):
    if view == "merchant" and user.role != "judge":
        raise HTTPException(403, "Only the shopkeeper can manage this order.")


def _can_simulate():
    return auth.config()["mode"] == "local" and not checkout.enabled()


def _touch(s):
    # Counter undo snapshots predate reservations and cannot be replayed across this boundary.
    s["revision"] += 1
    s["pending"] = {}
    s["undo"] = None


def _reserve(s, order, delta):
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
            if order["status"] == "accepted":
                _reserve(s, order, -1)
            order.update(status="expired", expiresAt=None)
            _touch(s)


def _transaction(request, user, operation):
    def apply(s):
        invites.authorize(s, user)
        now = request.app.state.clock()
        if s is None:
            s = start(True, now.date().isoformat(), user.store_key)
        s.setdefault("orders", {})
        s.setdefault("orderRequests", {})
        expire(s, now)
        return s, operation(s, now)

    try:
        result = request.app.state.db.transact(user.shop_id, apply)
    except RuleError as exc:
        raise HTTPException(409, str(exc)) from None
    if isinstance(result, HTTPException):
        raise result
    return result


def _version(s, body, *, initial_read=False):
    if body.revision != s["revision"]:
        raise HTTPException(
            409,
            "The shop has changed. Refresh and review the latest details.",
            headers={"X-Tinkili-Refresh": "catalogue"} if initial_read else None,
        )


def _name(s, user):
    return s["buyers"][invites.digest(user.uid)] if user.role == "shopper" else CUSTOMER


def _owns(order, user):
    return order.get("buyer") == invites.digest(user.uid)


def _order(s, order_id, buyer=None):
    if order_id not in s["orders"] or (buyer and not _owns(s["orders"][order_id], buyer)):
        raise HTTPException(404, "Order not found in this shop.")
    return s["orders"][order_id]


def _assert_status(order, *expected):
    if order["status"] not in expected:
        raise HTTPException(409, "This order has moved on. Refresh to see its status.")
    if order.get("verifying"):
        raise HTTPException(409, "Checking payment. Refresh in a moment.")


def _until(now):
    return (now + HOLD).isoformat(timespec="seconds")


def _stock(product, now):
    # A paid reservation must outlive the 24-hour demo even when pickup crosses midnight.
    return available(product, day_after(now.date().isoformat(), 1))


def _quote(s, items, now):
    seen, rows = set(), []
    for item in items:
        key, qty = item["item"], item["qty"]
        if key in seen or key not in s["products"]:
            raise HTTPException(422, "Select each listed product only once.")
        seen.add(key)
        p = s["products"][key]
        if _stock(p, now) < qty:
            raise HTTPException(
                409, f"Only {_stock(p, now)} units of {p['name']} available for pickup."
            )
        rows.append(dict(item=key, name=p["name"], unit=p["unit"], price=p["price"], qty=qty))
    return {"items": rows, "total": sum(row["price"] * row["qty"] for row in rows)}


def _amounts(order):
    return {
        "items": [{**row, "price": rupees(row["price"])} for row in order["items"]],
        "total": rupees(order["total"]),
    }


def _locked(order, now):
    return order.get("lockUntil") and datetime.fromisoformat(order["lockUntil"]) > now


def _public(order, view, now):
    result = {k: order[k] for k in ("id", "status", "createdAt", "expiresAt")}
    result.update(_amounts(order), customer=order.get("customer", CUSTOMER))
    if _locked(order, now):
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
            qty=_stock(p, now),
            **({"photo": p["photo"]} if p.get("photo") else {}),
        )
        for p in s["products"].values()
    ]


def session_id(user):
    return hashlib.sha256(f"{user.shop_id}|{user.uid}".encode()).hexdigest()[:24]


def _board(s, now, view, user):
    products = public_products(s, now)
    session = session_id(user)
    return dict(
        sessionId=session,
        revision=s["revision"],
        store=store_name(s),
        storeKey=s.get("storeKey", "lakshmi"),
        customer=_name(s, user),
        products=products,
        checkoutEnabled=checkout.enabled(),
        canSimulate=_can_simulate(),
        orders=[
            _public(order, view, now)
            for order in reversed(s["orders"].values())
            if view == "merchant" or _owns(order, user)
        ],
    )


def _request(s, body, action, order_id="", user_id=""):
    params = body.model_dump(exclude={"revision", "requestId"})
    payload = json.dumps([action, order_id, user_id, params], sort_keys=True)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    saved = s["orderRequests"].get(body.requestId)
    if saved and digest != saved["digest"]:
        raise HTTPException(409, "That request was already used for different details.")
    if not saved:
        _version(s, body)
    return digest, saved


def _record(s, body, digest, error=None):
    _touch(s)
    entries = s["orderRequests"]
    entries[body.requestId] = {"digest": digest, "error": error}
    if len(entries) > 500:
        del entries[next(iter(entries))]


@router.get("")
def board(request: Request, user: User, view: Literal["merchant", "shopper"] = "shopper"):
    _guard(view, user)
    return _transaction(request, user, lambda s, now: _board(s, now, view, user))


@router.post("/quote")
def quote(body: Basket, request: Request, user: User):
    def read(s, now):
        _version(s, body, initial_read=True)
        return {"revision": s["revision"], **_amounts(_quote(s, body.model_dump()["items"], now))}

    return _transaction(request, user, read)


@router.post("")
def create_order(body: Create, request: Request, user: User):
    def create(s, now):
        digest, saved = _request(s, body, "create", user_id=user.uid)
        if not saved:
            basket = _quote(s, body.model_dump()["items"], now)
            orders = s["orders"]
            if len(orders) >= 40:
                oldest = next((k for k, o in orders.items() if o["status"] in TERMINAL), None)
                if not oldest:
                    raise HTTPException(409, "Finish an open order before placing another.")
                del orders[oldest]
            key = secrets.token_hex(10)
            orders[key] = dict(
                id=key,
                buyer=invites.digest(user.uid),
                customer=_name(s, user),
                status="requested",
                createdAt=now.isoformat(timespec="seconds"),
                expiresAt=_until(now),
                **basket,
            )
            _record(s, body, digest)
        return _board(s, now, "shopper", user)

    return _transaction(request, user, create)


def _paid(order, payment):
    order.update(
        status="paid", expiresAt=None, payment=payment, pin=f"{secrets.randbelow(10000):04d}"
    )


def _complete(s, order, pin, now):
    _assert_status(order, "ready")
    if pin is None:
        raise HTTPException(422, "Enter the shopper’s four-digit pickup PIN.")
    if _locked(order, now):
        raise HTTPException(429, "Too many attempts. Wait five minutes before trying again.")
    if not secrets.compare_digest(order["pin"], pin):
        order["failures"] = order.get("failures", 0) + 1
        attempts = PIN_TRIES - order["failures"]
        if not attempts:
            order.update(failures=0, lockUntil=(now + timedelta(minutes=5)).isoformat())
            return "Incorrect pickup PIN. Try again in five minutes."
        return f"Incorrect pickup PIN. {attempts} attempts left."
    _reserve(s, order, -1)
    prices = {row["item"]: row["price"] for row in order["items"]}
    items = [{"item": row["item"], "qty": row["qty"]} for row in order["items"]]
    _, lines = sale(s, {"items": items}, now.date().isoformat(), online_prices=prices)
    order.update(status="completed", completedAt=now.isoformat(timespec="seconds"))
    order.pop("pin")
    s["history"].append(
        dict(
            time=order["completedAt"],
            title=f"Pickup · {order.get('customer', CUSTOMER)} · {rs(order['total'])}",
            lines=[*lines, store_name(s) + " · " + order["id"][-6:]],
            undone=False,
        )
    )
    s["history"] = s["history"][-100:]


def _advance(s, order, action, pin, now):
    if pin is not None and action != "complete":
        raise HTTPException(422, "Enter the pickup PIN only at handover.")
    if action == "accept":
        _assert_status(order, "requested")
        if _quote(s, order["items"], now)["items"] != order["items"]:
            raise HTTPException(
                409, "The product or price changed. Decline and request a new order."
            )
        _reserve(s, order, 1)
        order.update(status="accepted", expiresAt=_until(now))
    elif action in {"decline", "cancel"}:
        _assert_status(order, *("requested", "accepted") if action == "cancel" else ("requested",))
        if order.get("checkout"):
            raise HTTPException(409, "Check payment before releasing this reservation.")
        if order["status"] == "accepted":
            _reserve(s, order, -1)
        order.update(status="declined" if action == "decline" else "cancelled", expiresAt=None)
    elif action == "pay":
        if not _can_simulate():
            raise HTTPException(403, "Use Razorpay Test to pay for this order.")
        _assert_status(order, "accepted")
        _paid(order, "demo")
    elif action == "pack":
        _assert_status(order, "paid")
        order["status"] = "packing"
    elif action == "ready":
        _assert_status(order, "packing")
        order["status"] = "ready"
    elif action == "complete":
        return _complete(s, order, pin, now)


@router.post("/{order_id}/checkout")
def begin_checkout(order_id: str, body: Mutation, request: Request, user: User):
    return _gateway(order_id, body, request, user, verify=False)


@router.post("/{order_id}/verify")
def verify_checkout(order_id: str, body: Verify, request: Request, user: User):
    return _gateway(order_id, body, request, user, verify=True)


@router.post("/{order_id}/reconcile")
def reconcile(
    order_id: str,
    body: Mutation,
    request: Request,
    user: User,
    view: Literal["merchant", "shopper"] = "shopper",
):
    _guard(view, user)
    buyer = None if view == "merchant" else user
    nonce = secrets.token_hex(12)

    def claim(s, now):
        order = _order(s, order_id, buyer)
        if order["status"] in {"paid", "packing", "ready", "completed", "expired"}:
            return _board(s, now, view, user)
        _assert_status(order, "accepted")
        _version(s, body)
        if not order.get("checkout"):
            raise HTTPException(409, "No online checkout has been opened.")
        if order.get("checkAfter", 0) > now.timestamp():
            raise HTTPException(429, "Wait a few seconds before checking payment again.")
        order["checkAfter"] = now.timestamp() + 5
        order["verifying"] = {"nonce": nonce, "until": now.timestamp() + 60}
        return order["checkout"]["id"], order["total"]

    claimed = _transaction(request, user, claim)
    if isinstance(claimed, dict):
        return claimed
    error = None
    payment = None
    try:
        payment = checkout.recover(*claimed)
    except HTTPException as exc:
        error = exc

    def finish(s, now):
        order = _order(s, order_id, buyer)
        if order.get("verifying", {}).get("nonce") != nonce or order["status"] != "accepted":
            raise HTTPException(409, "Refresh before checking this order.")
        order.pop("verifying")
        if error:
            return error
        if payment:
            if any(o.get("payment") == payment for o in s["orders"].values()):
                return HTTPException(409, "This payment has already been used.")
            _paid(order, payment)
        elif datetime.fromisoformat(order["expiresAt"]) <= now:
            _reserve(s, order, -1)
            order.update(status="expired", expiresAt=None)
        else:
            return HTTPException(409, "No completed payment yet. Stock remains reserved.")
        _touch(s)
        return _board(s, now, view, user)

    return _transaction(request, user, finish)


@router.post("/{order_id}/{action}")
def step(
    order_id: str,
    action: Literal["accept", "decline", "cancel", "pay", "pack", "ready", "complete"],
    body: Step,
    request: Request,
    user: User,
):
    view = "merchant" if action in MERCHANT_ACTIONS else "shopper"
    _guard(view, user)

    def advance(s, now):
        digest, saved = _request(s, body, action, order_id, user.uid)
        if saved:
            error = saved["error"]
        else:
            buyer = user if view == "shopper" else None
            error = _advance(s, _order(s, order_id, buyer), action, body.pin, now)
            _record(s, body, digest, error)
        if error:
            return HTTPException(422, error)
        return _board(s, now, view, user)

    return _transaction(request, user, advance)


def _gateway(order_id, body, request, user, *, verify):
    nonce = secrets.token_hex(12)

    def claim(s, now):
        order = _order(s, order_id, user)
        digest, saved = _request(s, body, "verify" if verify else "checkout", order_id, user.uid)
        if saved and verify:
            return _board(s, now, "shopper", user)
        _assert_status(order, "accepted")
        if not checkout.enabled():
            raise HTTPException(503, "Razorpay Test is unavailable.")
        existing = order.get("checkout")
        if verify:
            if not existing or existing["id"] != body.razorpay_order_id:
                raise HTTPException(409, "The payment does not match this order.")
        elif existing:
            if datetime.fromisoformat(order["expiresAt"]) <= now + timedelta(minutes=6):
                raise HTTPException(409, "Checkout has closed. Check the payment status.")
            return existing
        order["verifying"] = {"nonce": nonce, "until": now.timestamp() + 60}
        return order["total"], digest

    claimed = _transaction(request, user, claim)
    if isinstance(claimed, dict):
        return claimed
    total, digest = claimed

    def finish(s, now, result=None):
        order = _order(s, order_id, user)
        if order.get("verifying", {}).get("nonce") != nonce or order["status"] != "accepted":
            raise HTTPException(409, "Refresh this order before resuming payment.")
        order.pop("verifying")
        if result is None:
            return None
        if not verify:
            order["checkout"] = result
            order["expiresAt"] = _until(now)
            return result
        if any(other.get("payment") == result for other in s["orders"].values()):
            return HTTPException(409, "This payment has already been used.")
        _paid(order, result)
        _record(s, body, digest)
        return _board(s, now, "shopper", user)

    try:
        if verify:
            data = body.model_dump(exclude={"requestId", "revision"})
            result = checkout.verify(order_id, total, body.razorpay_order_id, data)
            if result != body.razorpay_payment_id:
                raise HTTPException(409, "The payment reference does not match.")
        else:
            response = checkout.create(order_id, total, "tk_" + order_id)
            if response["amount"] != total or response["currency"] != "INR":
                raise HTTPException(409, "The checkout amount does not match.")
            result = {k: response[k] for k in ("id", "amount", "currency", "keyId")}
    except HTTPException:
        _transaction(request, user, finish)
        raise
    return _transaction(request, user, lambda s, now: finish(s, now, result))
