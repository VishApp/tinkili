import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException

from app import store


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
    db().charge("user", "192.0.2.3", 9999)

    def reserve(number):
        try:
            db().charge(str(number), f"192.0.2.{number}", 1)
            return 200
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(reserve, range(2))) == [200, 429]
    now += timedelta(minutes=1)
    db().charge("user", "192.0.2.3", 10000)


def test_per_user_and_ip_caps_do_not_charge_rejected_calls(tmp_path):
    db = store.SQLiteStore(tmp_path / "test.db")
    for user in range(5):
        for _ in range(20):
            db.charge(str(user), "192.0.2.1", 1)
        with pytest.raises(HTTPException) as caught:
            db.charge(str(user), "192.0.2.2", 1)
        assert caught.value.status_code == 429
    with pytest.raises(HTTPException) as caught:
        db.charge("next", "192.0.2.1", 1)
    assert caught.value.status_code == 429
    db.charge("next", "192.0.2.2", 9900)
    for value in (0, -1, 0.5, True):
        with pytest.raises(ValueError):
            db.charge("next", "192.0.2.2", value)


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
