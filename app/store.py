"""Atomic shop snapshots and shared spending limits. Callbacks may run more than once."""

import hashlib
import json
import os
import secrets
import sqlite3
import threading
from collections.abc import Callable
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import HTTPException

IST = timezone(timedelta(hours=5, minutes=30))
DEMO_LIFETIME = timedelta(days=1)
MAX_BYTES = 950 * 1024
UID_CALLS, IP_CALLS, DAILY_PAISE = 20, 100, 10_000
SHOPS, LIMITS = "tinkili_shops", "tinkili_limits"


def _now():
    return datetime.now(UTC)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Store:
    def transact(self, shop_id: str, fn: Callable[[dict | None], tuple[dict, Any]]) -> Any:
        def change(rows):
            old = rows[0]
            state, result = fn(json.loads(old["content"]) if old else None)
            if not isinstance(state, dict):
                raise TypeError("Expected a shop snapshot.")
            payload = json.dumps(state, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            if len(payload.encode()) > MAX_BYTES:
                raise HTTPException(507, "This shop is full. No changes were saved.")
            doc = {"content": payload}
            if shop_id.startswith("demo-"):
                doc["expiresAt"] = old["expiresAt"] if old else _now() + DEMO_LIFETIME
            return [doc], result

        return self._atomic(SHOPS, [shop_id], change)

    def charge(self, uid: str, ip: str, paise: int) -> None:
        if type(paise) is not int or paise <= 0:
            raise ValueError("A positive estimate in whole paise is required.")
        now = _now().astimezone(IST)
        day = now.date().isoformat()
        keys = [
            f"{day}-global",
            f"{day}-user-{_digest(day + uid)}",
            f"{day}-ip-{_digest(day + ip)}",
        ]
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)

        def reserve(rows):
            spend, user_calls, ip_calls = (row["content"] if row else 0 for row in rows)
            values = (spend + paise, user_calls + 1, ip_calls + 1)
            if any(n > cap for n, cap in zip(values, (DAILY_PAISE, UID_CALLS, IP_CALLS))):
                raise HTTPException(
                    429,
                    "Daily AI limit reached. Try again after midnight India time.",
                    headers={"Retry-After": str(max(1, int((midnight - now).total_seconds())))},
                )
            expiry = midnight + timedelta(days=6)
            return [{"content": n, "expiresAt": expiry} for n in values], None

        self._atomic(LIMITS, keys, reserve)

    def _atomic(self, bucket, keys, fn):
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
                    expires REAL, PRIMARY KEY(bucket, key)
                );
                CREATE INDEX IF NOT EXISTS record_expiry ON records(expires);
            """)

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
                "INSERT INTO records VALUES ('sessions', ?, 1, ?)",
                (uid, (_now() + DEMO_LIFETIME).timestamp()),
            )
            return uid, token

    def _atomic(self, bucket, keys, fn):
        with self._write() as db:
            rows = []
            for key in keys:
                row = db.execute(
                    "SELECT content, expires FROM records WHERE bucket=? AND key=?",
                    (bucket, key),
                ).fetchone()
                doc = {"content": row[0]} if row else None
                if row and row[1] is not None:
                    doc["expiresAt"] = datetime.fromtimestamp(row[1], UTC)
                rows.append(doc)
            docs, result = fn(rows)
            for key, old, doc in zip(keys, rows, docs, strict=True):
                if old != doc:
                    expiry = doc["expiresAt"].timestamp() if "expiresAt" in doc else None
                    db.execute(
                        "INSERT OR REPLACE INTO records VALUES (?, ?, ?, ?)",
                        (bucket, key, doc["content"], expiry),
                    )
            return result


# Coalesce competing lock upgrades inside a worker. Firestore still serializes across instances.
_SHOP_LOCKS = tuple(threading.Lock() for _ in range(128))


class FirestoreStore(Store):
    def __init__(self, db):
        self.db = db

    def _atomic(self, bucket, keys, fn):
        from google.cloud import firestore

        refs = [self.db.collection(bucket).document(key) for key in keys]

        @firestore.transactional
        def run(transaction):
            rows = [ref.get(transaction=transaction).to_dict() for ref in refs]
            now = _now()
            # Firestore TTL deletion is asynchronous. Enforce expiry on access.
            for index, row in enumerate(rows):
                if row and "expiresAt" in row and row["expiresAt"] <= now:
                    rows[index] = None
            docs, result = fn(rows)
            for ref, old, doc in zip(refs, rows, docs, strict=True):
                if old != doc:
                    transaction.set(ref, doc)
            return result

        from google.api_core.exceptions import Aborted, DeadlineExceeded, ServiceUnavailable

        lock = _SHOP_LOCKS[hash((bucket, keys[0])) % len(_SHOP_LOCKS)]
        with lock:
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
    from .auth import config

    settings = config()
    if settings["mode"] == "local":
        return local_store()
    from google.cloud import firestore

    return FirestoreStore(firestore.Client(project=settings["firebase"]["projectId"]))
