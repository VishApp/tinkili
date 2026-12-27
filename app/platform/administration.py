"""Private shop directory and access control, independent of the merchant ledger."""

import json
import re

from fastapi import HTTPException

from app.orders import lifecycle as orders
from app.platform import store
from app.shop import graph
from app.shop.locations import store_name

SHOP_ID = re.compile(r"(?:demo|owner)-[0-9a-f]{64}")
AUDIT_LIMIT = 30


def learning_summary(db, shop_id):
    if not SHOP_ID.fullmatch(shop_id):
        raise HTTPException(422, "Choose a valid shop.")

    def read(rows):
        doc = rows[0]
        if not doc:
            raise HTTPException(404, "This shop no longer exists.")
        state = json.loads(doc["content"])
        nodes = graph.subgraph(state, state["products"])
        pairs = {
            frozenset((sku, other))
            for sku, node in nodes.items()
            for other in node.get("boughtTogether", {})
        }
        now = store._now().timestamp()
        counts = {"receive": 0, "sale": 0, "buy": 0}
        for model in state.get("intentModels", {}).values():
            for sample in model.get("examples", []):
                label = sample["label"]
                if label in counts and sample["until"] > now:
                    counts[label] += 1
        return rows, {"skus": len(nodes), "relatedPairs": len(pairs), "activeExamples": counts}

    return db._atomic(store.SHOPS, [shop_id], read, administrative=True)


def _summary(shop_id, doc, now):
    state = json.loads(doc["content"])
    demo = shop_id.startswith("demo-")
    control = doc.get("control", {})
    revision = state["revision"]
    orders.expire(state, now)
    pickups = state.get("orders", {}).values()
    times = [entry["time"] for entry in state.get("history", [])]
    times.extend(o.get("completedAt") or o["createdAt"] for o in pickups)
    return {
        "id": shop_id,
        "name": store_name(state) if demo else "Owner shop",
        "demo": demo,
        "suspended": control.get("suspended", False),
        "version": control.get("version", 0),
        "revision": revision,
        "productCount": len(state["products"]),
        "openOrders": sum(o["status"] not in orders.TERMINAL for o in pickups),
        "lastActivity": max(times, default=None),
        "expiresAt": doc["expiresAt"].isoformat() if "expiresAt" in doc else None,
        "audit": control.get("audit", []),
    }


def list_shops(db, cursor=None, limit=30):
    if (cursor is not None and not SHOP_ID.fullmatch(cursor)) or not 1 <= limit <= 50:
        raise HTTPException(422, "Invalid shop page.")
    now = store._now()
    shops = []
    after = cursor or "demo-"
    while True:
        size = limit + 1 - len(shops)
        rows = db._shop_page(after, size)
        for shop_id, doc in db._hydrate(rows):
            if not SHOP_ID.fullmatch(shop_id) or ("expiresAt" in doc and doc["expiresAt"] <= now):
                continue
            if len(shops) == limit:
                return {"shops": shops, "nextCursor": shops[-1]["id"]}
            shops.append(_summary(shop_id, doc, now))
        if len(rows) < size:
            return {"shops": shops, "nextCursor": None}
        after = rows[-1][0]


def set_suspended(db, shop_id, suspended, version, reason, actor):
    reasons = {"abuse", "support", "maintenance"} if suspended else {"resolved"}
    if (
        not SHOP_ID.fullmatch(shop_id)
        or type(suspended) is not bool
        or type(version) is not int
        or version < 0
        or reason not in reasons
        or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,96}", actor)
    ):
        raise HTTPException(422, "Invalid shop control request.")

    def update(rows):
        doc = rows[0]
        if not doc:
            raise HTTPException(404, "This shop no longer exists.")
        now = store._now()
        shop = _summary(shop_id, doc, now)
        if version != shop["version"] or suspended == shop["suspended"]:
            raise HTTPException(409, "Access changed. Refresh the shop before trying again.")
        if suspended and shop["openOrders"]:
            raise HTTPException(409, "Finish open pickup orders before suspending this shop.")
        event = dict(at=now.isoformat(), actor=actor, reason=reason, suspended=suspended)
        control = dict(
            suspended=suspended,
            version=version + 1,
            audit=[event, *shop["audit"][: AUDIT_LIMIT - 1]],
        )
        return [{**doc, "control": control}], {**shop, **control}

    return db._atomic(store.SHOPS, [shop_id], update, administrative=True)
