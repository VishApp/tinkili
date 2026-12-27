"""Owner pickup using synthetic identity claims, isolated stores and local payments."""

import os
import re
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.orders import checkout, sweep
from app.platform import auth, invites, store


@pytest.fixture(params=["sqlite", "firestore"])
def session(request, monkeypatch, tmp_path):
    for key in ("K_SERVICE", "SARVAM_API_KEY", "RAZORPAY_TEST_KEY_ID", "RAZORPAY_TEST_KEY_SECRET"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "counter.sqlite"))
    monkeypatch.setenv("TINKILI_OWNER_EMAILS", "one@example.org,two@example.org")
    if request.param == "firestore":
        host = os.environ.get("TINKILI_TEST_EMULATOR")
        if not host:
            pytest.skip("Use a local Firestore emulator to run this case.")
        assert re.fullmatch(r"127\.0\.0\.1:\d+", host)
        monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", host)
        from google.auth.credentials import AnonymousCredentials
        from google.cloud import firestore

        monkeypatch.setattr(store, "SHOPS", "shops_" + uuid4().hex)
        monkeypatch.setattr(store, "LIMITS", "limits_" + uuid4().hex)
        fs = firestore.Client(project="demo-tinkili", credentials=AnonymousCredentials())
        request.addfinalizer(fs.close)
        monkeypatch.setattr(store, "make_store", lambda: store.FirestoreStore(fs))

    def principal(req, res):
        uid = req.headers["X-Fixture"]
        provider = "google.com" if uid in {"one", "two"} else "anonymous"
        return auth._principal(
            dict(
                uid=uid,
                email=uid + "@example.org",
                email_verified=True,
                firebase={"sign_in_provider": provider},
            ),
            "127.0.0.1",
        )

    monkeypatch.setattr(auth, "_identify", principal)
    with TestClient(main.app) as client:

        def api(actor, path, data=None, status=200, *, target=None):
            headers = {"X-Fixture": actor}
            if target:
                headers["X-Tinkili-Shop"] = target
            response = client.request(
                "GET" if data is None else "POST", "/api/" + path, headers=headers, json=data
            )
            assert response.status_code == status, (
                actor,
                path,
                response.status_code,
                response.text,
            )
            return response.json()

        yield api


def connect(call):
    assert not call("one", "orders?view=merchant")["products"]
    shop = call("one", "shop")
    sid = shop["shopId"]
    assert not shop["demo"] and not shop["products"]
    draft = call(
        "one",
        "plan",
        {
            "revision": 0,
            "action": {
                "type": "product",
                "name": "Juniper relish",
                "price": 37,
                "cost": 30,
                "qty": 10,
            },
        },
    )
    call("one", "confirm", {"token": draft["token"]})
    token = call("one", "invite", {"storeName": "Juniper Pantry"})["token"]
    assert call("guest", "join", {"token": token})["shopId"] == sid
    call("outsider", "join", {"token": token}, 403)
    return sid


def test_capabilities_revocation_and_expiry(session, monkeypatch):
    call = session
    sid = connect(call)
    for actor in ("outsider", "two"):
        call(actor, "orders", status=403, target=sid)
    for path in ("shop", "orders?view=merchant", "stores"):
        call("guest", path, status=403, target=sid)
    call("guest", "invite", {}, 403, target=sid)
    call("one", "orders", status=403)
    assert not call("two", "orders?view=merchant")["products"]
    token = call("one", "invite", {})["token"]
    future = invites.time.time() + 601
    with monkeypatch.context() as m:
        m.setattr(invites.time, "time", lambda: future)
        call("other", "join", {"token": token}, 403)
    call("one", "disconnect", {})
    call("guest", "orders", status=403, target=sid)


def place(call, sid):
    board = call("guest", "orders", target=sid)
    assert board["store"] == "Juniper Pantry" and board["storeKey"] == "owner"
    (product,) = board["products"]
    assert "cost" not in product and product["name"] == "Juniper relish"
    body = {
        "requestId": uuid4().hex,
        "revision": board["revision"],
        "items": [{"item": product["id"], "qty": 2}],
    }
    call("one", "orders", body, 403)
    result = call("guest", "orders", body, target=sid)
    oid = result["orders"][0]["id"]
    path = f"orders/{oid}/"
    accept = {"requestId": uuid4().hex, "revision": result["revision"]}
    call("guest", path + "accept", accept, 403, target=sid)
    call("one", path + "accept", accept)
    assert call("one", "shop")["products"][0]["reserved"] == 2
    return path


def test_pickup_replay_isolation_and_persistence(session, monkeypatch):
    call = session
    sid = connect(call)
    path = place(call, sid)
    token = call("one", "invite", {})["token"]
    call("other", "join", {"token": token})
    assert call("other", "orders", target=sid)["orders"] == []
    assert call("two", "orders?view=merchant")["orders"] == []
    board = call("guest", "orders", target=sid)
    pay = {"requestId": uuid4().hex, "revision": board["revision"]}
    call("other", path + "pay", pay, 404, target=sid)
    pin = call("guest", path + "pay", pay, target=sid)["orders"][0]["pin"]
    for action in ("pack", "ready", "complete"):
        merchant = call("one", "orders?view=merchant")
        assert "pin" not in merchant["orders"][0]
        body = {"requestId": uuid4().hex, "revision": merchant["revision"]}
        if action == "complete":
            body["pin"] = pin
        result = call("one", path + action, body)
        assert result == call("one", path + action, body)
    assert result["orders"][0]["status"] == "completed"
    shop = call("one", "shop")
    assert shop["products"][0]["qty"] == 8
    assert shop["reports"]["day"]["revenue"] == 74
    future = store._now() + timedelta(days=31)
    monkeypatch.setattr(store, "_now", lambda: future)
    assert call("one", "shop")["products"][0]["qty"] == 8


def test_owner_reservation_expiry(session, monkeypatch):
    sid = connect(session)
    place(session, sid)
    future = main.now() + timedelta(minutes=16)
    monkeypatch.setattr(main, "now", lambda: future)
    stock = session("one", "shop")["products"][0]
    assert stock["qty"] == 10 and stock["reserved"] == 0
    assert session("guest", "orders", target=sid)["orders"][0]["status"] == "expired"


def test_owner_expired_checkout_sweep(session, monkeypatch):
    sid = connect(session)
    path = place(session, sid)
    provider_id = "order_" + uuid4().hex
    monkeypatch.setattr(checkout, "enabled", lambda: True)
    monkeypatch.setattr(
        checkout,
        "create",
        lambda oid, amount, receipt: {
            "id": provider_id,
            "amount": amount,
            "currency": "INR",
            "keyId": "fixture",
        },
    )
    monkeypatch.setattr(checkout, "recover", lambda provider, total: None)
    board = session("guest", "orders", target=sid)
    session(
        "guest",
        path + "checkout",
        {"requestId": uuid4().hex, "revision": board["revision"]},
        target=sid,
    )
    future = main.now() + timedelta(minutes=16)
    assert sweep.run(main.app.state.db, future)["expired"] == 1
    assert session("one", "shop")["products"][0]["reserved"] == 0
    assert not any(sweep.run(main.app.state.db, future).values())
