import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException

from app.platform import store


@pytest.fixture
def emulator(monkeypatch):
    host = os.environ.get("TINKILI_TEST_EMULATOR")
    if not host:
        pytest.skip(
            "Set TINKILI_TEST_EMULATOR=127.0.0.1:8787 for local Firestore tests."
        )
    assert re.fullmatch(r"127\.0\.0\.1:\d+", host)
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", host)
    return host


@pytest.fixture(params=["sqlite", "firestore"])
def db(request, monkeypatch, tmp_path):
    if request.param == "sqlite":
        path = tmp_path / "test.db"
        return lambda: store.SQLiteStore(path)
    request.getfixturevalue("emulator")
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import firestore

    monkeypatch.setattr(store, "SHOPS", "shops_" + uuid4().hex)
    monkeypatch.setattr(store, "LIMITS", "limits_" + uuid4().hex)
    client = firestore.Client(
        project="demo-tinkili", credentials=AnonymousCredentials()
    )
    request.addfinalizer(client.close)
    return lambda: store.FirestoreStore(client)


def test_isolation_restart_rollback_and_size_limit(db):
    data = {"sales": [[1, "പാൽ"], [2, "दूध"]], "paid": False}
    assert db().transact("owner-a", lambda old: (data, old)) is None
    assert db().transact("owner-b", lambda old: ({}, old)) is None

    def fail(old):
        old["sales"].clear()
        raise HTTPException(409, "conflict")

    with pytest.raises(HTTPException) as caught:
        db().transact("owner-a", fail)
    assert caught.value.status_code == 409
    with pytest.raises(HTTPException) as caught:
        db().transact(
            "owner-a", lambda old: ({"x": "₹" * (store.MAX_BYTES // 3)}, None)
        )
    assert caught.value.status_code == 507
    assert db().transact("owner-a", lambda old: (old, old)) == data


def test_serializes_concurrent_shop_edits(db):
    first, second = db(), db()
    first.transact("owner-a", lambda old: ({"units": 0}, None))

    def add(client):
        def increment(data):
            data["units"] += 1
            return data, data["units"]

        return client.transact("owner-a", increment)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(add, (first, second))) == [1, 2]


def test_expiry_is_fixed_and_owners_persist(db, monkeypatch):
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    for key in ["demo-a", "owner-a"]:
        db().transact(key, lambda old: ({"n": 1}, None))
    now += timedelta(hours=23)
    assert db().transact("demo-a", lambda old: ({"n": 2}, old)) == {"n": 1}
    now += timedelta(hours=1)
    assert db().transact("demo-a", lambda old: ({}, old)) is None
    assert db().transact("owner-a", lambda old: ({}, old)) == {"n": 1}


def test_shared_spend_atomic_and_resets_at_ist_midnight(db, monkeypatch):
    now = datetime(2026, 12, 30, 18, 29, tzinfo=UTC)
    monkeypatch.setattr(store, "_now", lambda: now)
    monkeypatch.setattr(store, "DAILY_PAISE", 100)
    db().charge("user", "192.0.2.3", 99)

    def reserve(number):
        try:
            db().charge(str(number), f"192.0.2.{number}", 1)
            return 200
        except HTTPException as error:
            assert error.headers == {"Retry-After": "60", "X-Tinkili-Limit": "service"}
            return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(reserve, range(2))) == [200, 429]
    now += timedelta(minutes=1)
    db().charge("user", "192.0.2.3", 100)


def test_per_user_and_ip_caps_do_not_charge_rejected_calls(tmp_path, monkeypatch):
    db = store.SQLiteStore(tmp_path / "test.db")
    monkeypatch.setattr(store, "DAILY_PAISE", 301)
    for user in range(3):
        for _ in range(100):
            db.charge(str(user), "192.0.2.1", 1)
        with pytest.raises(HTTPException) as caught:
            db.charge(str(user), "192.0.2.2", 1)
        assert caught.value.status_code == 429
        assert caught.value.headers["X-Tinkili-Limit"] == "account"
    with pytest.raises(HTTPException) as caught:
        db.charge("next", "192.0.2.1", 1)
    assert caught.value.status_code == 429
    assert caught.value.headers["X-Tinkili-Limit"] == "network"
    db.charge("next", "192.0.2.2", 1)
    for value in (0, -1, 0.5, True):
        with pytest.raises(ValueError):
            db.charge("next", "192.0.2.2", value)


def test_prior_call_counts_survive_rollout(db, monkeypatch):
    now = datetime(2026, 12, 26, 12, tzinfo=UTC)
    monkeypatch.setattr(store, "_now", lambda: now)
    day = now.date().isoformat()
    keys = [
        f"{day}-global",
        f"{day}-user-{store._digest(day + 'alice')}",
        f"{day}-ip-{store._digest(day + 'network')}",
    ]
    db()._atomic(store.LIMITS, keys, lambda rows: ([{"content": n} for n in (293, 20, 39)], None))
    db().charge("alice", "network", 4)
    values = db()._atomic(store.LIMITS, keys, lambda rows: (rows, [r["content"] for r in rows]))
    assert values == [297, 21, 40]


def test_estimate_caps_are_atomic_and_reset_at_midnight(db, monkeypatch):
    now = datetime(2026, 12, 26, 18, 29, 59, 500000, tzinfo=UTC)
    monkeypatch.setattr(store, "_now", lambda: now)
    for name in ("a", "b", "c"):
        db().charge(name, "office", 1500)
    with pytest.raises(HTTPException) as caught:
        db().charge("a", "home", 1)
    assert caught.value.headers == {"Retry-After": "1", "X-Tinkili-Limit": "account"}
    assert "type simple requests" in caught.value.detail
    with pytest.raises(HTTPException) as caught:
        db().charge("d", "office", 501)
    assert caught.value.headers["X-Tinkili-Limit"] == "network"
    db().charge("d", "office", 500)
    db().charge("d", "home", 1000)
    now += timedelta(seconds=1)
    db().charge("a", "office", 1500)


def test_firestore_rules_deny_direct_reads_and_writes(emulator):
    base = f"http://{emulator}/v1/projects/demo-tinkili/databases/(default)/documents"
    with httpx.Client(trust_env=False) as client:
        for collection in (store.SHOPS, store.LIMITS):
            url = f"{base}/{collection}/example"
            assert client.get(url).status_code == 403
            assert client.patch(url, json={"fields": {}}).status_code == 403


def test_firestore_read_keeps_document_version_and_expiry(emulator):
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import firestore

    client = firestore.Client(project="demo-tinkili", credentials=AnonymousCredentials())
    try:
        backend = store.FirestoreStore(client)
        key = "demo-" + uuid4().hex
        ref = client.collection(store.SHOPS).document(key)
        backend.transact(key, lambda old: ({"count": 1}, None))
        before = ref.get()
        assert backend.transact(key, lambda old: (old, old["count"])) == 1
        after = ref.get()
        assert after.update_time == before.update_time
        assert after.get("expiresAt") == before.get("expiresAt")
    finally:
        client.close()


def test_large_shop_atomic_updates_history_and_retirement(db, monkeypatch):
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    shop = "owner-" + "a" * 64
    client = db()
    catalogue = {str(i): {"name": uuid4().hex, "stock": i, "description": "നല്ലത്" * 8}
                 for i in range(10000)}
    ledger = {str(i): {"bill": uuid4().hex, "total": 3 * i} for i in range(4000)}
    large = dict(products=catalogue, days=ledger)
    client.transact(shop, lambda _: (large, None))
    client.transact("demo-a", lambda _: (large, None))
    now += timedelta(days=2)
    assert client.transact("demo-a", lambda old: ({}, old)) is None
    assert db().transact(shop, lambda old: (old, old)) == large
    assert len(client._shop_page("owner", 5)) == 1
    def adjust(old):
        old["products"]["100"]["stock"] += 2
        return old, old["products"]["100"]["stock"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: client.transact(shop, adjust), range(2))) == [102, 104]
    def abort(old):
        old["days"].clear()
        raise HTTPException(409)
    with pytest.raises(HTTPException):
        client.transact(shop, abort)
    assert client.transact(shop, lambda old: ({"small": True}, old["days"])) == ledger
    assert client.transact(shop, lambda old: (old, old)) == {"small": True}


def test_missing_segment_cannot_be_overwritten(tmp_path):
    client = store.SQLiteStore(tmp_path / "corrupt.sqlite")
    client.transact("owner-a", lambda _: ({"days": ["z" * 1000] * 2000}, None))
    with client._write() as db:
        assert db.execute("DELETE FROM records WHERE key LIKE 'segment-%'").rowcount == 1
    with pytest.raises(HTTPException) as error:
        client.transact("owner-a", lambda _: ({}, None))
    assert error.value.status_code == 503
