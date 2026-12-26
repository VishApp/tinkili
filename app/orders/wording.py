"""A short-lived proof ties a shopper's interpretation to one exact submitted order."""

import hmac
import re
import time

from app.assistant import patterns


def _sign(key, user, line, proof):
    return patterns.digest(
        key,
        "order",
        user.shop_id,
        user.uid,
        user.role,
        proof,
        line["item"],
        line["name"],
        line["unit"],
        line["qty"],
    )


def issue(key, user, line, fingerprint):
    proof = f"{int(time.time()) + 600}.{fingerprint}"
    return f"{proof}.{_sign(key, user, line, proof)}"


def accept(state, key, user, lines, ticket):
    if not key or not ticket or len(lines) != 1:
        return
    if not re.fullmatch(r"[0-9]{10}\.[a-f0-9]{64}\.[a-f0-9]{64}", ticket):
        return
    expiry, fingerprint, signature = ticket.split(".")
    now = time.time()
    if int(expiry) > now and hmac.compare_digest(
        signature, _sign(key, user, lines[0], f"{expiry}.{fingerprint}")
    ):
        patterns.save(state, fingerprint, "basket", now)
