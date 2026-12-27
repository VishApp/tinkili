"""One scheduled pass over pickup orders. Run as a trusted job, never a public route."""

import json
from datetime import datetime

from fastapi import HTTPException

from app.platform import store

from . import checkout, lifecycle, settlement


def _expired(order, now):
    return (
        order["status"] == "accepted"
        and order.get("checkout")
        and datetime.fromisoformat(order["expiresAt"]) <= now
        and order.get("verifying", {}).get("until", 0) <= now.timestamp()
    )


def _check(db, shop, expected, now):
    provider_id = expected["checkout"]["id"]
    payment = checkout.recover(provider_id, expected["total"])

    def apply(s):
        order = s and s["orders"].get(expected["id"])
        if (
            not order
            or not _expired(order, now)
            or order["checkout"]["id"] != provider_id
            or order["total"] != expected["total"]
        ):
            raise HTTPException(409, "Order changed while checking payment.")
        order.pop("verifying", None)
        if payment:
            if any(o.get("payment") == payment for o in s["orders"].values()):
                raise HTTPException(409, "Duplicate payment reference.")
            lifecycle.mark_paid(order, payment)
            lifecycle.touch(s)
        else:
            lifecycle.reserve(s, order, -1)
            order.update(status="expired", expiresAt=None)
            lifecycle.touch(s, affected=lifecycle.item_ids(order))
        return s, order["status"]

    return db.transact(shop, apply)


def _release_unpaid(db, shop, now):
    def apply(s):
        if not s:
            raise HTTPException(409, "The shop is no longer available.")
        revision = s["revision"]
        lifecycle.expire(s, now)
        return s, s["revision"] - revision

    return db.transact(shop, apply)


def run(db, now):
    counts = dict(paid=0, expired=0, refundsChecked=0, deferred=0)
    cursor = "demo-"
    while rows := db._shop_page(cursor, 25):
        for shop, doc in db._hydrate(rows):
            if not shop.startswith(("demo-", "owner-")):
                continue
            if doc.get("control", {}).get("suspended") or ("expiresAt" in doc and doc["expiresAt"] <= now):
                continue
            orders = json.loads(doc["content"]).get("orders", {}).values()
            if any(
                order["status"] in ("accepted", "requested")
                and not order.get("checkout")
                and datetime.fromisoformat(order["expiresAt"]) <= now
                and order.get("verifying", {}).get("until", 0) <= now.timestamp()
                for order in orders
            ):
                try:
                    counts["expired"] += _release_unpaid(db, shop, now)
                except HTTPException:
                    counts["deferred"] += 1
            for order in orders:
                try:
                    if _expired(order, now):
                        counts[_check(db, shop, order, now)] += 1
                    elif order.get("refund", {}).get("status") in {"pending", "requested"}:
                        settlement.refund(db, shop, order["id"])
                        counts["refundsChecked"] += 1
                except HTTPException:
                    counts["deferred"] += 1
        cursor = rows[-1][0]
    return counts


if __name__ == "__main__":
    if not checkout.enabled():
        raise SystemExit("Set Razorpay Test credentials before running a payment sweep.")
    print(json.dumps(run(store.make_store(), store._now())))
