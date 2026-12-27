"""Shop-scoped, explicitly approved report selections. Never cache answers or prompts."""

import hmac
import json
import re
import unicodedata
from datetime import datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException

from app.assistant import questions
from app.platform import store
from app.platform.administration import SHOP_ID
from app.reports.grounding import reusable
from app.reports.windows import LABEL
from app.shop.domain import norm

from .memory_key import signing_key

LIMIT = 50
LIFETIME = timedelta(days=30)
_ID = re.compile(r"[a-f0-9]{32}")
_CORRECTIONS = sorted(
    "average_bill bills cash collected credit credit_sales expiry inventory items_sold list margin "
    "online out pickups price profit requests restock revenue slow stock stock_value top units_total "
    "unsold upi".split()
)
_FIELDS = {"type", "topic", "item", "period", "view", "days"}


def _valid(recipe):
    if not isinstance(recipe, dict) or set(recipe) - _FIELDS or recipe.get("type") != "query":
        return False
    topic = recipe.get("topic")
    if not isinstance(topic, str) or topic not in questions.TOPICS:
        return False
    if recipe.get("period", "day") not in tuple(LABEL):
        return False
    if recipe.get("view", "auto") not in ("auto", "compare", "trend", "breakdown"):
        return False
    if "days" in recipe and (type(recipe["days"]) is not int or not 1 <= recipe["days"] <= 30):
        return False
    if "item" not in recipe:
        return topic != "units"
    item = recipe["item"]
    return (
        topic in questions.PRODUCT
        and isinstance(item, str)
        and 0 < len(item) <= 100
        and item == norm(item)
        and not re.search(r"[\x00-\x1f@<>]", item)
    )


def _fingerprint(shop, text, key):
    if not key or not text or not isinstance(shop, str) or not SHOP_ID.fullmatch(shop):
        return None
    text = " ".join(unicodedata.normalize("NFC", text.casefold()).split()).rstrip(" .?!।")
    if not text:
        return None
    secret = hmac.digest(
        signing_key(key).encode(), b"tinkili:learning:v1:" + shop.encode(), "sha256"
    )
    return hmac.digest(secret, text.encode(), "sha256").hex()


def _update(db, shop, fn):
    if not isinstance(shop, str) or not SHOP_ID.fullmatch(shop):
        raise HTTPException(422, "Choose a valid shop.")

    def apply(rows):
        now = store._now()
        saved = json.loads(rows[0]["content"]) if rows[0] else []
        rules = [r for r in saved if datetime.fromisoformat(r["expiresAt"]) > now]
        result = fn(rules, now)
        if not rules and not saved:
            return rows, result
        expiry = max((datetime.fromisoformat(r["expiresAt"]) for r in rules), default=now)
        return [{"content": json.dumps(rules, separators=(",", ":")), "expiresAt": expiry}], result

    return db._atomic(store.LIMITS, ["learn-" + shop], apply)


def lookup(db, shop_id, text, key):
    fingerprint = _fingerprint(shop_id, text, key)
    if not fingerprint:
        return None

    def find(rules, now):
        for rule in rules:
            if rule["fingerprint"] == fingerprint and rule["status"] == "approved":
                recipe = rule["recipe"]
                return recipe if _valid(recipe) and reusable(text, recipe) else None

    return _update(db, shop_id, find)


def suggest(db, shop_id, text, key, recipe, lang):
    from app.assistant.sarvam import LANGUAGES

    if not _valid(recipe) or not reusable(text, recipe):
        return None
    fingerprint = _fingerprint(shop_id, text, key)
    if not fingerprint:
        return None
    code = (lang or "").lower().replace("_", "-").split("-")[0]
    code = {"hinglish": "hi", "or": "od"}.get(code, code)
    if code not in LANGUAGES:
        code = "und"
    candidate = uuid4().hex

    def add(rules, now):
        for rule in rules:
            if rule["fingerprint"] == fingerprint:
                if rule["status"] != "pending" or rule["recipe"] != recipe:
                    return None
                rule["seen"] += 1
                rule["updatedAt"] = now.isoformat()
                return rule["id"]
        if len(rules) >= LIMIT:
            # Repeated traffic must never evict an approved selection or lift a block.
            pending = [r for r in rules if r["status"] == "pending"]
            if not pending:
                return None
            rules.remove(min(pending, key=lambda r: r["updatedAt"]))
        rules.append(
            dict(
                id=candidate,
                fingerprint=fingerprint,
                recipe=recipe,
                lang=code,
                actor="model",
                status="pending",
                seen=1,
                createdAt=now.isoformat(),
                updatedAt=now.isoformat(),
                expiresAt=(now + LIFETIME).isoformat(),
            )
        )
        return candidate

    return _update(db, shop_id, add)


def approve(db, shop_id, id):
    if not isinstance(id, str) or not _ID.fullmatch(id):
        return False

    def confirm(rules, now):
        for rule in rules:
            if rule["id"] == id and rule["status"] == "pending" and _valid(rule["recipe"]):
                rule.update(status="approved", actor="merchant", updatedAt=now.isoformat())
                return True
        return False

    return _update(db, shop_id, confirm)


def _public(rules):
    rows = []
    for rule in sorted(rules, key=lambda r: r["updatedAt"], reverse=True):
        recipe = rule["recipe"]
        rows.append(
            dict(
                id=rule["id"],
                topic=recipe["topic"],
                period=recipe.get("period", "day"),
                view=recipe.get("view", "auto"),
                hasItem="item" in recipe,
                lang=rule["lang"],
                actor=rule["actor"],
                status=rule["status"],
                seen=rule["seen"],
                createdAt=rule["createdAt"],
                updatedAt=rule["updatedAt"],
                expiresAt=rule["expiresAt"],
                **({"days": recipe["days"]} if "days" in recipe else {}),
            )
        )
    return {"rules": rows, "topics": _CORRECTIONS}


def list_rules(db, shop_id):
    return _update(db, shop_id, lambda rules, now: _public(rules))


def moderate(db, shop_id, id, status, actor, topic=None):
    if (
        not isinstance(id, str)
        or not _ID.fullmatch(id)
        or status not in ("approved", "disabled", "removed")
        or not isinstance(actor, str)
        or not re.fullmatch(r"op-[0-9a-f]{12}", actor)
        or (topic is not None and (status != "approved" or topic not in _CORRECTIONS))
    ):
        raise HTTPException(422, "Invalid report rule change.")

    def change(rules, now):
        rule = next((r for r in rules if r["id"] == id), None)
        if not rule:
            raise HTTPException(404, "This rule no longer exists.")
        if status == "removed":
            rules.remove(rule)
        else:
            recipe = rule["recipe"]
            if topic is not None:
                if "item" in recipe:
                    raise HTTPException(422, "Product-specific rules cannot change scope.")
                recipe = {
                    "type": "query",
                    "topic": topic,
                    "period": recipe.get("period", "day"),
                    **({"days": recipe["days"]} if "days" in recipe else {}),
                }
            if status == "approved" and not _valid(recipe):
                raise HTTPException(422, "This rule is no longer supported.")
            rule.update(status=status, actor=actor, recipe=recipe, updatedAt=now.isoformat())
        return _public(rules)

    return _update(db, shop_id, change)


def _merchant_view(rules):
    fields = ("id", "topic", "period", "view", "lang", "hasItem", "expiresAt")
    return {
        "rules": [
            {key: row[key] for key in fields}
            for row in _public(rules)["rules"]
            if row["status"] == "approved"
        ]
    }


def merchant_rules(db, shop_id):
    return _update(db, shop_id, lambda rules, now: _merchant_view(rules))


def forget(db, shop_id, rule_id):
    """Owners can forget a saved selection. An operator block is never removed here."""

    def remove(rules, now):
        rule = next((r for r in rules if r["id"] == rule_id and r["status"] == "approved"), None)
        if rule is None:
            raise HTTPException(404, "This saved calculation is unavailable.")
        rules.remove(rule)
        return _merchant_view(rules)

    return _update(db, shop_id, remove)
