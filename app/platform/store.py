"""Atomic shop snapshots and shared spending limits. Callbacks may run more than once."""

import hashlib
import json
import math
import os
import secrets
import sqlite3
import threading
from collections.abc import Callable
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from app.platform import budget, snapshot

IST = timezone(timedelta(hours=5, minutes=30))
DEMO_LIFETIME = timedelta(days=1)
MAX_BYTES = snapshot.MAX_BYTES
UID_CALLS, IP_CALLS = 100, 300
SHOP_PAISE = 2_500
UID_PAISE, IP_PAISE, DAILY_PAISE = 1_500, 5_000, 10_000
SHOPS, LIMITS = "tinkili_shops", "tinkili_limits"


def _now():
    return datetime.now(UTC)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class ShopSuspended(HTTPException):
    def __init__(self):
        super().__init__(403, "This shop is temporarily suspended.")


def _changes(keys, fn, read, related, administrative):
    rows = [read(key) for key in keys]
    if not administrative and any(row and row.get("control", {}).get("suspended") for row in rows):
        raise ShopSuspended()
    docs, result = fn(rows)
    changes = list(zip(keys, rows, docs, strict=True))
    if related and rows != docs:
        for key, update in related(rows[0], docs[0]).items():
            old = read(key)
            changes.append((key, old, update(old)))
    return changes, result


class Store:
    def transact(
        self, shop_id: str, fn: Callable[[dict | None], tuple[dict, Any]], *, related=None
    ) -> Any:
        def change(rows):
            old = rows[0]
            state, result = fn(json.loads(old["content"]) if old else None)
            if not isinstance(state, dict):
                raise TypeError("Expected a shop snapshot.")
            payload = json.dumps(state, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            doc = {**(old or {}), "content": payload}
            if shop_id.startswith("demo-"):
                doc["expiresAt"] = old["expiresAt"] if old else _now() + DEMO_LIFETIME
            return [doc], result

        return self._atomic(SHOPS, [shop_id], change, related=related)

    def _hydrate(self, pairs):
        # Decode one shop at a time. A page of expanded ledgers can exceed the service memory.
        for key, doc in pairs:
            if snapshot.segmented(doc):
                row = None
                if "expiresAt" not in doc or doc["expiresAt"] > _now():
                    row = self._atomic(
                        SHOPS, [key], lambda rows: (rows, rows[0]), administrative=True
                    )
                # Keep the page cursor even if the shop expires between the query and read.
                doc = row or {"expiresAt": datetime.min.replace(tzinfo=UTC)}
            if doc:
                yield key, doc

    def check_active(self, shop_id: str) -> None:
        self._atomic(SHOPS, [shop_id], lambda rows: (rows, None))

    def _shop_page(self, after, limit):
        raise NotImplementedError

    def charge(self, uid: str, ip: str, paise: int) -> None:
        if type(paise) is not int or paise <= 0:
            raise ValueError("A positive estimate in whole paise is required.")
        from app.platform.usage import CURRENT, account_id, baseline

        meter = CURRENT.get()
        now = _now().astimezone(IST)
        day = now.date().isoformat()
        user, network = _digest(day + uid), _digest(day + ip)
        limits = [
            (f"{day}-global", paise, DAILY_PAISE, "service", None),
            (f"{day}-user-{user}", 1, UID_CALLS, "account", "calls"),
            (f"{day}-ip-{network}", 1, IP_CALLS, "network", None),
            (f"{day}-userSpend-{user}", paise, UID_PAISE, "account", "paise"),
            (f"{day}-ipSpend-{network}", paise, IP_PAISE, "network", None),
        ]
        if meter:
            shard = int(user[:8], 16) % budget.SHARDS
            limits[0] = (f"{day}-global-{shard:02}", paise, DAILY_PAISE, "service", None)
            if meter.shop:
                limits.append((f"{day}-shopSpend-{_digest(day + meter.shop)}", paise, SHOP_PAISE, "shop", None))
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)

        def reserve(rows):
            docs = []
            usage = rows[1].get("usage") if rows[1] else None
            restored = baseline(json.loads(usage) if usage else {})
            for row, (_, amount, cap, scope, field) in zip(rows, limits, strict=True):
                total = round((row["content"] if row else 0) + amount, 6)
                offset = restored[field] if field else 0
                if round(total - offset, 6) > cap:
                    target = {"account": "your account", "network": "this network", "service": "Tinkili", "shop": "this shop"}
                    raise HTTPException(
                        429,
                        f"This request exceeds today’s AI limit for {target[scope]}. "
                        "You can still type simple requests or use the buttons. "
                        "The limit resets at midnight IST."
                        + (f" Account ID {account_id(uid)}." if scope == "account" else ""),
                        headers={
                            "Retry-After": str(math.ceil((midnight - now).total_seconds())),
                            "X-Tinkili-Limit": scope,
                        },
                    )
                # Retain only daily totals and per-account receipts for 30 IST dates.
                ttl = 29 if len(docs) < 2 else 6
                docs.append({"content": total, "expiresAt": midnight + timedelta(days=ttl)})
            index = None
            if meter:
                docs[1]["usage"], index = meter.reserve(rows[1], uid, now, paise)
            elif rows[1] and "usage" in rows[1]:
                docs[1]["usage"] = rows[1]["usage"]
            return docs, index

        keys = [key for key, *_ in limits]
        if meter:
            index = budget.reserve(self, LIMITS, keys, reserve, DAILY_PAISE,
                                   (midnight, math.ceil((midnight - now).total_seconds())))
            meter.reservation = self, keys[1], index, (keys[0], *keys[3:]), paise
        else:
            self._atomic(LIMITS, keys, reserve)

    def _atomic(self, bucket, keys, fn, *, related=None, administrative=False):
        raise NotImplementedError


class SQLiteStore(Store):
    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS records (
                    bucket TEXT NOT NULL, key TEXT NOT NULL, content NOT NULL,
                    expires REAL, control TEXT, usage TEXT, PRIMARY KEY(bucket, key)
                );
                CREATE INDEX IF NOT EXISTS record_expiry ON records(expires);
            """)

            db.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in db.execute("PRAGMA table_info(records)")}
            if "control" not in columns:
                db.execute("ALTER TABLE records ADD COLUMN control TEXT")
            if "usage" not in columns:
                db.execute("ALTER TABLE records ADD COLUMN usage TEXT")
            db.commit()

    @contextmanager
    def _write(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM records WHERE expires <= ?", (_now().timestamp(),))
            yield db

    def session(self, cookie: str | None) -> tuple[str, str | None]:
        with self._write() as db:
            if cookie and len(cookie) == 43:
                uid = _digest(cookie)
                if db.execute(
                    "SELECT 1 FROM records WHERE bucket='sessions' AND key=?", (uid,)
                ).fetchone():
                    return uid, None
            token = secrets.token_urlsafe(32)
            uid = _digest(token)
            db.execute(
                "INSERT INTO records (bucket, key, content, expires) VALUES ('sessions', ?, 1, ?)",
                (uid, (_now() + DEMO_LIFETIME).timestamp()),
            )
            return uid, token

    @staticmethod
    def _document(row):
        if not row:
            return None
        doc = {"content": row[0]}
        if row[1] is not None:
            doc["expiresAt"] = datetime.fromtimestamp(row[1], UTC)
        if row[2]:
            doc["control"] = json.loads(row[2])
        if row[3]:
            doc["usage"] = row[3]
        return doc

    def _shop_page(self, after, limit):
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            rows = db.execute(
                "SELECT key, content, expires, control, usage FROM records WHERE bucket=? "
                "AND key>? AND key<'p' AND (expires IS NULL OR expires>?) ORDER BY key LIMIT ?",
                (SHOPS, after, _now().timestamp(), limit),
            )
            pairs = [(row[0], self._document(row[1:])) for row in rows]
        return pairs

    def _atomic(self, bucket, keys, fn, *, related=None, administrative=False):
        with self._write() as db:

            def read(key):
                row = db.execute(
                    "SELECT content, expires, control, usage FROM records WHERE bucket=? AND key=?",
                    (bucket, key),
                ).fetchone()
                return self._document(row)

            if bucket == SHOPS:
                changes, result = snapshot.transaction(_changes, keys, fn, read, related, administrative)
            else:
                changes, result = _changes(keys, fn, read, related, administrative)
            for key, old, doc in changes:
                if old and doc is None:
                    db.execute("DELETE FROM records WHERE bucket=? AND key=?", (bucket, key))
                elif old != doc:
                    expiry = doc["expiresAt"].timestamp() if "expiresAt" in doc else None
                    control = json.dumps(doc["control"]) if "control" in doc else None
                    db.execute(
                        "INSERT OR REPLACE INTO records (bucket, key, content, expires, control, usage) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (bucket, key, doc["content"], expiry, control, doc.get("usage")),
                    )
            return result


# Coalesce competing lock upgrades inside a worker. Firestore still serializes across instances.
_SHOP_LOCKS = tuple(threading.Lock() for _ in range(128))


class FirestoreStore(Store):
    def __init__(self, db):
        self.db = db

    def _shop_page(self, after, limit):
        collection = self.db.collection(SHOPS)
        # The shop prefixes demo- and owner- sort before photo- in the same collection.
        query = (
            collection.order_by("__name__")
            .start_after({"__name__": collection.document(after)})
            .end_before({"__name__": collection.document("p")})
            .limit(limit)
        )
        return [(doc.id, doc.to_dict()) for doc in query.stream()]

    def _atomic(self, bucket, keys, fn, *, related=None, administrative=False):
        from google.cloud import firestore

        collection = self.db.collection(bucket)

        @firestore.transactional
        def run(transaction):
            now = _now()

            prefetched = {}
            if bucket == LIMITS and len(keys) > 1:
                refs = [collection.document(key) for key in keys]
                prefetched = {
                    doc.id: doc.to_dict() for doc in self.db.get_all(refs, transaction=transaction)
                }

            def read(key):
                row = (prefetched[key] if key in prefetched else
                       collection.document(key).get(transaction=transaction).to_dict())
                # Firestore TTL deletion is asynchronous. Enforce expiry on access.
                if row and "expiresAt" in row and row["expiresAt"] <= now:
                    return None
                return row

            if bucket == SHOPS:
                changes, result = snapshot.transaction(_changes, keys, fn, read, related, administrative)
            else:
                changes, result = _changes(keys, fn, read, related, administrative)
            for key, old, doc in changes:
                if old and doc is None:
                    transaction.delete(collection.document(key))
                elif old != doc:
                    transaction.set(collection.document(key), doc)
            return result

        from google.api_core.exceptions import Aborted, DeadlineExceeded, ServiceUnavailable

        # A grant and its later receipt can share an IP or account even when
        # their first keys differ. Use a stable order to avoid lock upgrades.
        stripes = {hash((bucket, key)) % len(_SHOP_LOCKS) for key in keys}
        with ExitStack() as locks:
            for stripe in sorted(stripes):
                locks.enter_context(_SHOP_LOCKS[stripe])
            try:
                return run(self.db.transaction())
            except (Aborted, DeadlineExceeded, ServiceUnavailable, ValueError) as exc:
                if isinstance(exc, ValueError) and not isinstance(exc.__cause__, Aborted):
                    raise
                raise HTTPException(503, "The shop is busy. Retry the same request.") from None


@lru_cache(maxsize=8)
def _open_local(path):
    return SQLiteStore(path)


def local_store() -> SQLiteStore:
    return _open_local(os.environ.get("TINKILI_DB", "tinkili.sqlite3"))


def make_store() -> Store:
    from app.platform.auth import config

    settings = config()
    if settings["mode"] == "local":
        return local_store()
    from google.cloud import firestore

    return FirestoreStore(firestore.Client(project=settings["firebase"]["projectId"]))
