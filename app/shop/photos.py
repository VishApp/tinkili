"""Only product references live in the shop snapshot. Images have their own TTL."""

import json
import re
import secrets
from datetime import timedelta
from io import BytesIO

from fastapi import HTTPException, Response
from PIL import Image, ImageOps

from app.platform import invites, store
from app.shop.domain import RuleError

MAX_BYTES = 700 * 1024
MAX_SIDE = 1280
STAGING = timedelta(hours=1)
DAILY_LIMITS = (60, 240, 1500)
MISSING = "Upload the product photo again before saving."


def _key(shop_id, photo_id):
    return f"photo-{shop_id}-{photo_id}"


def _limit(db, user):
    now = store._now().astimezone(store.IST)
    day = now.date().isoformat()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    keys = [
        f"photo-{day}-user-{invites.digest(day + user.uid)}",
        f"photo-{day}-ip-{invites.digest(day + user.ip)}",
        f"photo-{day}-global",
    ]

    def reserve(rows):
        counts = [(row["content"] if row else 0) + 1 for row in rows]
        if any(count > cap for count, cap in zip(counts, DAILY_LIMITS, strict=True)):
            raise HTTPException(
                429,
                "Daily photo limit reached. Try again after midnight India time.",
                headers={"Retry-After": str(max(1, int((midnight - now).total_seconds())))},
            )
        return [{"content": n, "expiresAt": midnight} for n in counts], None

    db._atomic(store.LIMITS, keys, reserve)


def _jpeg(raw):
    try:
        with Image.open(BytesIO(raw), formats=("JPEG",)) as source:
            if source.format != "JPEG" or max(source.size) > MAX_SIDE:
                raise HTTPException(422, "Choose a JPEG up to 1280 × 1280 pixels.")
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.info.clear()
            for quality in (85, 65):
                result = BytesIO()
                image.save(result, format="JPEG", quality=quality)
                if result.tell() <= MAX_BYTES:
                    return result.getvalue()
    except (
        Image.DecompressionBombError,
        OSError,
        ValueError,
        TypeError,
        SyntaxError,
        OverflowError,
    ):
        raise HTTPException(422, "Choose a valid JPEG photo.") from None
    raise HTTPException(413, "Choose a smaller product photo.")


def upload(db, user, photo):
    if photo.content_type != "image/jpeg":
        raise HTTPException(415, "Choose a JPEG photo.")
    raw = photo.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "Choose a JPEG up to 700 KiB.")
    _limit(db, user)
    data = _jpeg(raw)
    photo_id = secrets.token_hex(16)
    doc = {"content": data, "expiresAt": store._now() + STAGING}

    def save(rows):
        if rows[0]:
            raise HTTPException(409, "Upload the photo again.")
        return [doc], {"id": photo_id}

    return db._atomic(store.SHOPS, [_key(user.shop_id, photo_id)], save)


def validate(db, shop_id, photo_id):
    key = _key(shop_id, photo_id)
    if not db._atomic(store.SHOPS, [key], lambda rows: (rows, bool(rows[0]))):
        raise RuleError(MISSING)


def _ids(products):
    return {p["photo"] for p in products.values() if p and p.get("photo")}


def _retained(doc):
    state = json.loads(doc["content"])
    undo = state.get("undo") or {}
    return _ids(state["products"]) | _ids(undo.get("products", {}))


def reconcile(shop_id):
    def changes(before, after):
        previous, current = _retained(before), _retained(after)

        def attach(photo):
            if not photo:
                raise HTTPException(409, MISSING)
            saved = {"content": photo["content"]}
            if "expiresAt" in after:
                saved["expiresAt"] = after["expiresAt"]
            return saved

        def release(photo):
            return {**photo, "expiresAt": store._now() + STAGING} if photo else None

        updates = {_key(shop_id, key): attach for key in current - previous}
        # Demo photos already expire with their shop. Reset needn't load them all.
        if "expiresAt" not in after:
            updates.update({_key(shop_id, key): release for key in previous - current})
        return updates

    return changes


def fetch(db, user, photo_id):
    missing = HTTPException(404, "Product photo unavailable.")
    if not re.fullmatch("[0-9a-f]{32}", photo_id):
        raise missing

    def read(rows):
        shop, photo = rows
        state = json.loads(shop["content"]) if shop else None
        invites.authorize(state, user)
        if not state or not photo or photo_id not in _ids(state["products"]):
            raise missing
        return rows, Response(photo["content"], media_type="image/jpeg")

    return db._atomic(store.SHOPS, [user.shop_id, _key(user.shop_id, photo_id)], read)
