"""Pickup endpoints. Transaction callbacks may replay, so gateway I/O stays outside them."""

import hashlib
import json
import os
import secrets
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Request

from app.platform import invites

from . import access, checkout, lifecycle, metrics, views, wording
from .access import User
from .lifecycle import MERCHANT_ACTIONS, TERMINAL
from .schemas import Basket, Create, Mutation, Step, Verify

router = APIRouter(prefix="/api/orders")


def _guard(view, user):
    if view == "merchant" and user.role != "judge":
        raise HTTPException(403, "Only the shopkeeper can manage this order.")


def _order(s, order_id, buyer=None):
    if order_id not in s["orders"] or (buyer and not access.owns(s["orders"][order_id], buyer)):
        raise HTTPException(404, "Order not found in this shop.")
    return s["orders"][order_id]


def _request(s, body, action, order_id="", user_id=""):
    params = body.model_dump(exclude={"revision", "requestId", "wording"})
    payload = json.dumps([action, order_id, user_id, params], sort_keys=True)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    saved = s["orderRequests"].get(body.requestId)
    if saved and digest != saved["digest"]:
        raise HTTPException(409, "That request was already used for different details.")
    if not saved:
        access.check_revision(s, body)
    return digest, saved


def _record(s, body, digest, error=None):
    lifecycle.touch(s)
    entries = s["orderRequests"]
    entries[body.requestId] = {"digest": digest, "error": error}
    if len(entries) > 500:
        del entries[next(iter(entries))]


@router.get("")
def board(request: Request, user: User, view: Literal["merchant", "shopper"] = "shopper"):
    _guard(view, user)
    return access.transact(request, user, lambda s, now: views.board(s, now, view, user))


@router.post("/quote")
def quote(body: Basket, request: Request, user: User):
    def read(s, now):
        access.check_revision(s, body, initial_read=True)
        return {
            "revision": s["revision"],
            **views.amounts(lifecycle.quote_items(s, body.model_dump()["items"], now)),
        }

    return access.transact(request, user, read)


@router.post("")
def create_order(body: Create, request: Request, user: User):
    def create(s, now):
        digest, saved = _request(s, body, "create", user_id=user.uid)
        if not saved:
            basket = lifecycle.quote_items(s, body.model_dump()["items"], now)
            orders = s["orders"]
            if len(orders) >= metrics.BOARD_LIMIT:
                oldest = next((k for k, o in orders.items() if o["status"] in TERMINAL), None)
                if not oldest:
                    raise HTTPException(409, "Finish an open order before placing another.")
                metrics.archive(s, orders.pop(oldest), now.date().isoformat())
            key = secrets.token_hex(10)
            orders[key] = dict(
                id=key,
                buyer=invites.digest(user.uid),
                customer=views.customer_name(s, user),
                status="requested",
                createdAt=now.isoformat(timespec="seconds"),
                expiresAt=lifecycle.hold_until(now),
                **basket,
            )
            _record(s, body, digest)
            wording.accept(s, os.environ.get("SARVAM_API_KEY", "").strip(), user,
                           basket["items"], body.wording)
        return views.board(s, now, "shopper", user)

    return access.transact(request, user, create)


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
            return views.board(s, now, view, user)
        lifecycle.require_status(order, "accepted")
        access.check_revision(s, body)
        if not order.get("checkout"):
            raise HTTPException(409, "No online checkout has been opened.")
        if order.get("checkAfter", 0) > now.timestamp():
            raise HTTPException(429, "Wait a few seconds before checking payment again.")
        order["checkAfter"] = now.timestamp() + 5
        order["verifying"] = {"nonce": nonce, "until": now.timestamp() + 60}
        return order["checkout"]["id"], order["total"]

    claimed = access.transact(request, user, claim)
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
            lifecycle.mark_paid(order, payment)
        elif datetime.fromisoformat(order["expiresAt"]) <= now:
            lifecycle.reserve(s, order, -1)
            order.update(status="expired", expiresAt=None)
        else:
            return HTTPException(409, "No completed payment yet. Stock remains reserved.")
        lifecycle.touch(s)
        return views.board(s, now, view, user)

    return access.transact(request, user, finish)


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
            error = lifecycle.advance(
                s,
                _order(s, order_id, buyer),
                action,
                body.pin,
                now,
                allow_simulation=views.can_simulate(),
            )
            _record(s, body, digest, error)
        if error:
            return HTTPException(422, error)
        return views.board(s, now, view, user)

    return access.transact(request, user, advance)


def _gateway(order_id, body, request, user, *, verify):
    nonce = secrets.token_hex(12)

    def claim(s, now):
        order = _order(s, order_id, user)
        digest, saved = _request(s, body, "verify" if verify else "checkout", order_id, user.uid)
        if saved and verify:
            return views.board(s, now, "shopper", user)
        lifecycle.require_status(order, "accepted")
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

    claimed = access.transact(request, user, claim)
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
            order["expiresAt"] = lifecycle.hold_until(now)
            return result
        if any(other.get("payment") == result for other in s["orders"].values()):
            return HTTPException(409, "This payment has already been used.")
        lifecycle.mark_paid(order, result)
        _record(s, body, digest)
        return views.board(s, now, "shopper", user)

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
        access.transact(request, user, finish)
        raise
    return access.transact(request, user, lambda s, now: finish(s, now, result))
