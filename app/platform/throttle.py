"""A shared UID and network token bucket, including requests which never reach AI."""

import math
from datetime import timedelta

from fastapi import HTTPException

from app.platform import store

PER_MINUTE = (60, 180)
EXPENSIVE = {"/api/plan", "/api/listen", "/api/voice", "/api/basket",
             "/api/pickup-preview", "/api/stores/list", "/api/confirm"}


def enforce(request, user):
    path = request.url.path
    if request.method != "POST" or (path not in EXPENSIVE and not path.startswith("/api/orders")):
        return
    take(request.app.state.db, user.uid, user.ip)


def take(db, uid, ip):
    keys = ["rate-user-" + store._digest(uid), "rate-network-" + store._digest(ip)]

    def consume(rows):
        now = store._now()
        docs = []
        for row, limit, scope in zip(rows, PER_MINUTE, ("account", "network"), strict=True):
            available = limit
            if row:
                elapsed = max(0, (now - row["expiresAt"] + timedelta(minutes=2)).total_seconds())
                available = min(limit, row["content"] + elapsed * limit / 60)
            if available < 1:
                wait = math.ceil((1 - available) * 60 / limit)
                raise HTTPException(429, "Too many requests. Please wait a moment and try again.",
                                    headers={"Retry-After": str(wait), "X-Tinkili-Rate-Limit": scope})
            docs.append({"content": available - 1, "expiresAt": now + timedelta(minutes=2)})
        return docs, None

    db._atomic(store.LIMITS, keys, consume)
