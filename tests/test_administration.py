import json
import os
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.platform import auth, store
from app.platform.administration import list_shops, set_suspended
from app.shop import domain, photos

DEMO = "demo-" + "a" * 64
SECOND = "demo-" + "b" * 64
OWNER = "owner-" + "c" * 64
OPERATOR = "ops-123"
EMULATOR = os.getenv("TINKILI_TEST_EMULATOR")


@pytest.fixture(params=["sqlite", "firestore"] if EMULATOR else ["sqlite"])
def db(request, tmp_path, monkeypatch):
    if request.param == "sqlite":
        return store.SQLiteStore(tmp_path / "studio.db")
    assert re.fullmatch(r"127\.0\.0\.1:\d+", EMULATOR)
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", EMULATOR)
    monkeypatch.setattr(store, "SHOPS", "shops_" + uuid4().hex)
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import firestore

    client = firestore.Client(project="demo-tinkili", credentials=AnonymousCredentials())
    request.addfinalizer(client.close)
    return store.FirestoreStore(client)


def seed(db, key=DEMO, branch="lakshmi", **changes):
    state = domain.start(key.startswith("demo-"), "2026-12-26", branch)
    state.update(changes)
    db.transact(key, lambda _: (state, None))
    return state


def test_directory_projects_only_safe_fields_and_pages_exclude_photos(db):
    seed(db, OWNER)
    seed(db, SECOND, "green")
    seed(db, history=[dict(time="2026-12-26T10:00:00+05:30", title="secret transaction")])
    db._atomic(store.SHOPS, ["photo-" + DEMO], lambda _: ([{"content": b"jpeg"}], None))
    page = list_shops(db, limit=2)
    assert [s["name"] for s in page["shops"]] == ["Lakshmi Stores", "Green Basket"]
    assert page["nextCursor"] == SECOND
    first = page["shops"][0]
    assert first["lastActivity"] == "2026-12-26T10:00:00+05:30"
    assert first["demo"] and first["productCount"] == 7 and first["openOrders"] == 0
    assert not first["suspended"] and first["version"] == 0 and first["audit"] == []
    assert not any(x in json.dumps(page) for x in ["secret transaction", "Asha", "Milk", "balance"])
    other = list_shops(db, page["nextCursor"], 40)
    assert other["nextCursor"] is None and len(other["shops"]) == 1
    owner = other["shops"][0]
    assert owner["id"] == OWNER and owner["expiresAt"] is None and not owner["demo"]


def test_suspend_restore_is_scoped_audited_and_atomic(db):
    original = seed(db, revision=4)
    seed(db, SECOND, "daily")
    expiry = list_shops(db)["shops"][0]["expiresAt"]

    def change(_):
        try:
            return set_suspended(db, DEMO, True, 0, "maintenance", OPERATOR)
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(change, range(2)))
    assert results.count(409) == 1
    suspended = next(result for result in results if isinstance(result, dict))
    assert suspended["suspended"] and suspended["version"] == 1
    assert suspended["revision"] == 4 and suspended["expiresAt"] == expiry
    assert list_shops(db)["shops"][0] == suspended
    with pytest.raises(store.ShopSuspended):
        db.transact(DEMO, lambda _: pytest.fail("Ran suspended shop callback"))
    with pytest.raises(store.ShopSuspended):
        db.check_active(DEMO)
    guest = auth.Principal("user", DEMO, True, "shopper", "testclient")
    with pytest.raises(store.ShopSuspended):
        photos.fetch(db, guest, "a" * 32)
    db.check_active(SECOND)
    assert db.transact(SECOND, lambda s: (s, s["storeKey"])) == "daily"
    restored = set_suspended(db, DEMO, False, 1, "resolved", OPERATOR)
    assert restored["version"] == 2 and not restored["suspended"]
    assert restored["audit"][0]["actor"] == OPERATOR
    assert [event["reason"] for event in restored["audit"]] == ["resolved", "maintenance"]
    assert db.transact(DEMO, lambda s: (s, s)) == original
    db.transact(DEMO, lambda s: ({**s, "revision": 5}, None))
    refreshed = list_shops(db)["shops"][0]
    assert refreshed == {**restored, "revision": 5}
    with pytest.raises(HTTPException) as exc:
        set_suspended(db, DEMO, True, 0, "abuse", OPERATOR)
    assert exc.value.status_code == 409


def test_expiry_removes_audit_and_ghost_rows_and_cannot_restore_deleted_shops(db, monkeypatch):
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    seed(db)
    seed(db, OWNER)
    now += timedelta(hours=23)
    set_suspended(db, DEMO, True, 0, "support", OPERATOR)
    now += timedelta(hours=1)
    assert [row["id"] for row in list_shops(db, limit=1)["shops"]] == [OWNER]
    with pytest.raises(HTTPException) as exc:
        set_suspended(db, DEMO, False, 1, "resolved", OPERATOR)
    assert exc.value.status_code == 404
    seed(db)
    assert list_shops(db)["shops"][0]["audit"] == []


def test_open_orders_block_suspension_even_if_checkout_deadline_passed(db):
    now = store._now()
    order = dict(status="requested", createdAt=now.isoformat(), expiresAt=now.isoformat())
    for change in (
        {"status": "paid"},
        {"checkout": True},
        {"expiresAt": (now + timedelta(minutes=15)).isoformat()},
    ):
        seed(db, orders={"order": {**order, **change}})
        with pytest.raises(HTTPException) as exc:
            set_suspended(db, DEMO, True, 0, "abuse", OPERATOR)
        assert exc.value.status_code == 409
    seed(db, orders={"order": order})
    assert set_suspended(db, DEMO, True, 0, "abuse", OPERATOR)["openOrders"] == 0


def test_invalid_controls_and_bad_cursors_fail_closed(db):
    seed(db)
    for key, version, reason in [
        (DEMO, -1, "abuse"),
        (DEMO, 0, "resolved"),
        ("photo-123", 0, "support"),
    ]:
        with pytest.raises(HTTPException) as exc:
            set_suspended(db, key, True, version, reason, OPERATOR)
        assert exc.value.status_code == 422
    for cursor, size in [("../bad", 1), (None, 0), (None, 51)]:
        with pytest.raises(HTTPException) as exc:
            list_shops(db, cursor, size)
        assert exc.value.status_code == 422
    assert not list_shops(db)["shops"][0]["suspended"]


def test_existing_local_storage_upgrades_with_data_and_sessions_intact(tmp_path):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE records (bucket TEXT, key TEXT, content NOT NULL, expires REAL, PRIMARY KEY(bucket,key))"
        )
        conn.execute(
            "INSERT INTO records VALUES (?,?,?,NULL)",
            (store.SHOPS, OWNER, '{"revision": 7, "products": {}}'),
        )
    db = store.SQLiteStore(path)
    assert set_suspended(db, OWNER, True, 0, "support", OPERATOR)["revision"] == 7
    restarted = store.SQLiteStore(path)
    assert list_shops(restarted)["shops"][0]["suspended"]
    uid, cookie = db.session(None)
    assert restarted.session(cookie) == (uid, None)


def test_shop_suspension_freezes_counter_and_pickup_but_keeps_other_stores_available(
    monkeypatch, tmp_path
):
    from fastapi.testclient import TestClient

    from app import main

    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "session.db"))
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with TestClient(main.app) as merchant:
        ledger = merchant.get("/api/shop").json()
        shop_id = ledger["shopId"]
        db = main.app.state.db
        set_suspended(db, shop_id, True, 0, "maintenance", OPERATOR)
        assert merchant.get("/api/shop").status_code == 403
        assert merchant.get("/api/orders").status_code == 403
        assert merchant.post("/api/plan", json={"text": "today", "revision": 0}).status_code == 403
        assert {s["key"] for s in merchant.get("/api/stores").json()} == {"green", "nila", "daily"}
        set_suspended(db, shop_id, False, 1, "resolved", OPERATOR)
        assert merchant.get("/api/shop").json() == ledger
        assert len(merchant.get("/api/stores").json()) == 4
