"""Razorpay Test Mode. The integer amount and provider order come from the shop."""

import hashlib
import hmac
import os
import re

import httpx
from fastapi import HTTPException


def enabled():
    return bool(
        re.fullmatch(r"rzp_test_[A-Za-z0-9]+", os.getenv("RAZORPAY_TEST_KEY_ID", ""))
        and os.getenv("RAZORPAY_TEST_KEY_SECRET", "").strip()
    )


def _keys():
    if not enabled():
        raise HTTPException(503, "Test payments are unavailable.")
    return os.environ["RAZORPAY_TEST_KEY_ID"], os.environ["RAZORPAY_TEST_KEY_SECRET"]


def _request(path, body=None, *, headers=None):
    try:
        r = httpx.request(
            "GET" if body is None else "POST",
            "https://api.razorpay.com/v1/" + path,
            json=body,
            auth=_keys(),
            headers=headers,
            timeout=12,
        )
        r.raise_for_status()
        result = r.json()
        if isinstance(result, dict):
            return result
    except (httpx.HTTPError, ValueError):
        pass
    raise HTTPException(502, "Razorpay Test is unavailable. Check your order and retry.")


def create(order_id: str, amount_paise: int, receipt: str) -> dict:
    key, _ = _keys()
    if not 100 <= amount_paise <= 50_000_00:
        raise HTTPException(422, "Choose an order between ₹1 and ₹50,000.")
    body = {
        "amount": amount_paise,
        "currency": "INR",
        "receipt": receipt[:40],
        "notes": {"tinkili_order": order_id},
    }
    result = _request("orders", body)
    if (
        type(result.get("amount")) is not int
        or result.get("amount") != amount_paise
        or result.get("currency") != "INR"
        or not re.fullmatch("order_[a-zA-Z0-9]+", str(result.get("id")))
    ):
        raise HTTPException(502, "Check the test order before paying.")
    return dict(id=result["id"], amount=amount_paise, currency="INR", keyId=key)


def signed_reference(order_id: str, checkout_id: str, data: dict) -> str:
    _, secret = _keys()
    payment = data.get("razorpay_payment_id") or ""
    signature = data.get("razorpay_signature") or ""
    if (
        not order_id
        or not checkout_id
        or data.get("razorpay_order_id") != checkout_id
        or not isinstance(payment, str)
        or not re.fullmatch(r"pay_[a-zA-Z0-9]{6,56}", payment)
        or not isinstance(signature, str)
        or not re.fullmatch(r"[a-f0-9]{64}", signature)
    ):
        raise HTTPException(422, "This payment does not match the order.")
    expected = hmac.new(
        secret.encode(), f"{checkout_id}|{payment}".encode(), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(422, "Payment verification failed.")
    return payment


def verify(order_id: str, amount_paise: int, checkout_id: str, data: dict) -> str:
    payment = signed_reference(order_id, checkout_id, data)
    return _capture(_request("payments/" + payment), checkout_id, amount_paise, payment)


def _capture(result, checkout_id, amount_paise, payment):
    if (
        result.get("order_id") != checkout_id
        or result.get("id") != payment
        or type(result.get("amount")) is not int
        or result.get("amount") != amount_paise
        or result.get("currency") != "INR"
        or type(result.get("amount_refunded", 0)) is not int
        or result.get("amount_refunded", 0)
        or result.get("status") != "captured"
        or result.get("captured") is not True
    ):
        raise HTTPException(
            409, "Payment is not confirmed yet. Retry verification before paying again."
        )
    return payment


def recover(checkout_id, amount_paise):
    data = _request(f"orders/{checkout_id}/payments")
    items = data.get("items")
    if (
        not isinstance(items, list)
        or type(data.get("count")) is not int
        or data.get("count") != len(items)
        or any(not isinstance(item, dict) or item.get("order_id") != checkout_id for item in items)
    ):
        raise HTTPException(502, "Payment status is unavailable. Stock remains reserved.")
    if any(
        item.get("status") not in ("failed", "captured")
        or (item["status"] == "failed" and item.get("captured", False) is not False)
        for item in items
    ):
        raise HTTPException(409, "Unresolved payment attempt. Stock remains reserved.")
    captured = [item for item in items if item.get("status") == "captured"]
    if len(captured) == 1:
        payment = captured[0].get("id")
        if isinstance(payment, str) and re.fullmatch(r"pay_[a-zA-Z0-9]{6,56}", payment):
            return _capture(captured[0], checkout_id, amount_paise, payment)
    if any(item.get("status") != "failed" for item in items):
        raise HTTPException(409, "Payment is still being checked. Stock remains reserved.")
    return None


def refund(payment, amount, refund_id=None, attempt=0):
    if not re.fullmatch(r"pay_[a-zA-Z0-9]{6,56}", payment):
        raise HTTPException(409, "Check the payment reference.")
    if refund_id:
        if not re.fullmatch(r"rfnd_[a-zA-Z0-9]{1,64}", refund_id):
            raise HTTPException(409, "Check the refund reference.")
        result = _request(f"payments/{payment}/refunds/{refund_id}")
    else:
        seed = f"tinkili:full-refund:{payment}" + (f":{attempt}" if attempt else "")
        identity = hashlib.sha256(seed.encode()).hexdigest()[:32]
        result = _request(
            f"payments/{payment}/refund",
            {"amount": amount, "receipt": identity},
            headers={"X-Refund-Idempotency": identity},
        )
    if (
        not re.fullmatch(r"rfnd_[a-zA-Z0-9]{1,64}", str(result.get("id")))
        or (refund_id and result["id"] != refund_id)
        or result.get("payment_id") != payment
        or type(result.get("amount")) is not int
        or result.get("amount") != amount
        or result.get("currency") != "INR"
        or result.get("status") not in {"pending", "processed", "failed"}
    ):
        raise HTTPException(502, "Refund confirmation is unavailable. Check again.")
    return {"id": result["id"], "status": result["status"], **({"attempt": attempt} if attempt else {})}
