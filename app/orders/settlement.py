"""Provider callbacks and idempotent refunds. No payment I/O inside a transaction."""

import hashlib
import hmac
import json
import os
import re
import secrets

from fastapi import HTTPException

from app.platform import activity, store

from . import checkout, lifecycle

DUE = ("requested", "pending")


def _key(provider_id):
    return "webhook-" + hashlib.sha256(provider_id.encode()).hexdigest()


def route(shop_id, order_id, provider_id):
    def bind(before, after):
        def link(old):
            content = json.dumps([shop_id, order_id])
            if old and old["content"] != content:
                raise HTTPException(409, "This checkout is already linked to another order.")
            doc = {"content": content}
            if "expiresAt" in after:
                doc["expiresAt"] = after["expiresAt"]
            return doc

        return {_key(provider_id): link}

    return bind


def verify_event(raw, signature):
    secret = os.getenv("RAZORPAY_TEST_WEBHOOK_SECRET", "").strip()
    if not secret or not checkout.enabled():
        raise HTTPException(503, "Test payment notifications are disabled.")
    if not re.fullmatch("[a-f0-9]{64}", signature) or not hmac.compare_digest(
        signature, hmac.digest(secret.encode(), raw, "sha256").hex()
    ):
        raise HTTPException(401, "Invalid payment notification.")
    try:
        payload = json.loads(raw)
        event = payload["event"]
        if event not in ("payment.captured", "payment.failed"):
            return None
        payment = payload["payload"]["payment"]["entity"]
        if (
            re.fullmatch(r"order_[A-Za-z0-9]{1,64}", payment["order_id"])
            and re.fullmatch(r"pay_[A-Za-z0-9]{6,56}", payment["id"])
            and event == "payment." + payment["status"]
            and (event != "payment.failed" or payment.get("captured", False) is False)
            and type(payment["amount"]) is int
            and isinstance(payment["currency"], str)
        ):
            return payment
    except (ValueError, TypeError, KeyError):
        pass
    raise HTTPException(400, "Invalid payment event.")


def notify(db, payment):
    provider_id = payment["order_id"]
    target = db._atomic(store.SHOPS, [_key(provider_id)], lambda rows: (rows, rows[0]))
    if not target:
        return
    shop, order_id = json.loads(target["content"])
    activity.identify(shop)

    def apply(s):
        order = s and s.get("orders", {}).get(order_id)
        if not order or order.get("checkout", {}).get("id") != provider_id:
            raise HTTPException(409, "Checkout is no longer available.")
        if payment["amount"] != order["total"] or payment["currency"] != "INR":
            raise HTTPException(409, "Payment does not match this order.")
        if payment["status"] == "failed":
            # A failed attempt does not prove that another attempt cannot capture.
            if order["status"] == "accepted":
                order["attemptFailed"] = True
            return s, []
        ref = checkout._capture(payment, provider_id, order["total"], payment["id"])
        if order.get("payment") == ref:
            return s, [None] if order.get("refund", {}).get("status") in DUE else []
        if any(o.get("payment") == ref for o in s["orders"].values()):
            raise HTTPException(409, "Conflicting payment reference.")
        if order.get("payment"):
            # The shopper paid this checkout twice: keep the first payment, refund the other.
            extra = order.setdefault("extraPayments", {})
            if ref not in extra:
                extra[ref] = {"status": "requested"}
                lifecycle.touch(s)
            return s, [ref] if extra[ref]["status"] in DUE else []
        order.pop("verifying", None)
        if order["status"] == "accepted":
            lifecycle.mark_paid(order, ref)
        elif order["status"] in {"expired", "cancelled"}:
            order.update(payment=ref, refund={"status": "requested"})
        else:
            raise HTTPException(409, "Unexpected order state.")
        lifecycle.touch(s)
        return s, [None] if order.get("refund") else []

    for extra in db.transact(shop, apply):
        refund(db, shop, order_id, extra)


def record(order, payment=None):
    """The refund for the order's payment, or for an extra captured payment."""
    return order.get("refund") if payment is None else order.get("extraPayments", {}).get(payment)


def due(order):
    """Which refund the board should check next: None for the order's own, or an extra payment."""
    if order.get("refund", {}).get("status") in DUE:
        return {"payment": None}
    for ref, row in order.get("extraPayments", {}).items():
        if row["status"] in DUE:
            return {"payment": ref}
    return None


def refund(db, shop, order_id, payment=None):
    nonce = secrets.token_hex(12)

    def claim(s):
        order = s and s.get("orders", {}).get(order_id)
        row = order and record(order, payment)
        if not row:
            raise HTTPException(409, "No refund requested for this order.")
        if row["status"] in ("processed", "simulated"):
            return s, None
        if order.get("verifying", {}).get("until", 0) > store._now().timestamp():
            raise HTTPException(409, "Refund in progress. Check again in a moment.")
        order["verifying"] = {"nonce": nonce, "until": store._now().timestamp() + 60}
        # A failed refund is final at the gateway, so a retry is a new attempt with a new key.
        failed = row["status"] == "failed"
        attempt = row.get("attempt", 0) + failed
        return s, (payment or order["payment"], order["total"], None if failed else row.get("id"), attempt)

    claimed = db.transact(shop, claim)
    if not claimed:
        return
    result = None

    def finish(s):
        order = s and s.get("orders", {}).get(order_id)
        if not order or order.get("verifying", {}).get("nonce") != nonce:
            raise HTTPException(409, "Refresh and check the refund status.")
        order.pop("verifying")
        if result and result != record(order, payment):
            affected = ()
            if payment is not None:
                order["extraPayments"][payment] = result
            else:
                order["refund"] = result
                if result["status"] == "processed" and order["status"] in {"paid", "packing", "ready"}:
                    lifecycle.reserve(s, order, -1)
                    order.update(status="cancelled", expiresAt=None)
                    order.pop("pin", None)
                    affected = lifecycle.item_ids(order)
            lifecycle.touch(s, affected=affected)
        return s, None

    try:
        result = checkout.refund(*claimed)
    finally:
        db.transact(shop, finish)
