import json
import os
import re
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main, studio
from app.platform import activity, store

HEADERS = {"X-Tinkili-Studio": "1", "X-Tinkili-Operator": "operator-test"}
SHOPS = "/api/studio/shops"
STATUS = "/api/studio/status"
EVENTS = "/api/studio/activity"


@pytest.fixture
def counter(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "shop.sqlite"))
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with TestClient(main.app) as client:
        assert client.get("/api/shop").status_code == 200
        yield client


@pytest.fixture
def admin(counter, monkeypatch):
    monkeypatch.setenv("STUDIO_OPERATOR", sha256(b"owner").hexdigest())
    monkeypatch.setenv("STUDIO_AUDIENCE", "studio-qa")
    monkeypatch.setattr(studio.app.state, "db", main.app.state.db, raising=False)

    def verified(token, certs, audience):
        assert audience == "studio-qa"
        if token == "bad":
            raise ValueError
        return {"sub": "owner" if token == "operator-test" else "other", "email_verified": True}

    monkeypatch.setattr(studio.id_token, "verify_oauth2_token", verified)
    client = TestClient(studio.app, headers=HEADERS)
    yield client
    client.close()


def test_no_studio_in_public_app(counter):
    for path in (SHOPS, STATUS, EVENTS, "/studio.html", "/assets/studio-foo.js"):
        assert counter.get(path, headers=HEADERS).status_code == 404
    if (main.DIST / "sw.js").exists():
        assert "studio" not in counter.get("/sw.js").text


def test_private_service_requires_authorized_operator(admin, monkeypatch):
    for headers in (
        {"X-Tinkili-Operator": "bad"}, {"X-Tinkili-Operator": "not-owner"},
        {"Sec-Fetch-Site": "cross-site"}, {"X-Tinkili-Studio": "0"},
    ):
        assert admin.get(SHOPS, headers=headers).status_code == 403
        assert admin.post(STATUS, headers=headers, json={
            "id": "demo-" + "0" * 64, "suspended": True, "reason": "support", "version": 0,
        }).status_code == 403
    assert admin.get(EVENTS, headers={"X-Tinkili-Operator": ""}).status_code == 401
    assert admin.get(EVENTS + "?shop=unknown").status_code == 422
    assert admin.get(SHOPS).headers["cache-control"] == "no-store"
    monkeypatch.delenv("STUDIO_OPERATOR")
    assert admin.get(SHOPS).status_code == 401


def test_private_control_and_public_enforcement(admin, counter, monkeypatch):
    initial = counter.get("/api/shop").json()
    sid = initial["shopId"]
    before = admin.get(SHOPS).json()["shops"][0]
    assert before["id"] == sid and before["suspended"] is False
    args = dict(id=sid, suspended=True, version=0, reason="support")
    assert admin.post(STATUS, json={**args, "actor": "fake"}).status_code == 422
    suspended = admin.post(STATUS, json=args).json()
    assert suspended["suspended"] and suspended["audit"][0]["actor"].startswith("op-")
    assert admin.post(STATUS, json=args).status_code == 409
    assert counter.get("/api/shop").status_code == 403
    assert counter.post("/api/plan", json={"revision": 0, "text": "milk"}).status_code == 403
    assert counter.post("/api/voice", files={"audio": ("order.wav", b"silent")}).status_code == 403
    assert counter.post("/api/photos", files={"photo": ("test.jpg", b"x")}).status_code == 403
    assert counter.post("/api/listen", json={
        "text": "a", "lang": "en-IN", "signature": "0" * 64, "expires": 1,
    }).status_code == 403
    assert len(counter.get("/api/stores").json()) == 3
    args.update(version=1, suspended=False, reason="resolved")
    restored = admin.post(STATUS, json=args).json()
    assert not restored["suspended"] and len(restored["audit"]) == 2
    assert counter.get("/api/shop").json()["revision"] == 0
    assert len(counter.get("/api/stores").json()) == 4


def test_per_shop_telemetry_does_not_store_content(counter, admin):
    sid = counter.get("/api/shop").json()["shopId"]
    events = []
    for question in ("Today what are the sales?", "How many milk packets got sold?",
                     "How many mystery widgets got sold?", "Asha took 2 milk"):
        r = counter.post("/api/plan", json={
            "revision": 0, "text": question, "context": {"kind": "sales", "period": "day"},
        })
        assert r.status_code == 200
        events.append(r.headers["x-tinkili-event"])
    rows = admin.get(EVENTS, params={"shop": sid}).json()["events"]
    assert [row["id"] for row in reversed(rows)] == events
    assert [r["outcome"] for r in rows] == ["review", "clarify", "answer", "answer"]
    assert rows[2]["intent"] == "units" and rows[2]["context"] == "sales"
    assert rows[3]["intent"] == "revenue" and rows[3]["source"] == "ledger"
    assert not any(word in json.dumps(rows) for word in ("milk", "widgets", "Asha", "₹", "token"))
    assert [(r.get("check") or "").split(":")[0] for r in rows] == ["", "item_sales.sold_query", "", ""]
    assert not admin.get(EVENTS, params={"shop": "demo-" + "e" * 64}).json()["events"]


def test_rejected_customer_cannot_pollute_another_shops_activity(counter, admin):
    target = "demo-" + "e" * 64
    r = counter.post("/api/voice", files={"audio": ("order.wav", b"x")},
                     headers={"X-Tinkili-Shop": target})
    assert r.status_code == 403
    assert not admin.get(EVENTS, params={"shop": target}).json()["events"]


def test_failed_monitor_write_cannot_block_report(counter, monkeypatch):
    class Failure:
        def __getattr__(self, key):
            raise RuntimeError("temporary failure")

    saved = activity._write
    monkeypatch.setattr(activity, "_write", lambda db, event: saved(Failure(), event))
    r = counter.post("/api/plan", json={"revision": 0, "text": "milk packets sold today?"})
    assert r.status_code == 200 and r.json()["insight"]["kind"] == "units"


def test_firestore_activity_window_and_scope(monkeypatch):
    host = os.environ.get("TINKILI_TEST_EMULATOR", "")
    if not host:
        pytest.skip("Run with the local Firestore emulator.")
    assert host.startswith("127.0.0.1:")
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import firestore

    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", host)
    monkeypatch.setattr(activity, "COLLECTION", "activity_" + uuid4().hex)
    db = store.FirestoreStore(firestore.Client(project="demo-tinkili", credentials=AnonymousCredentials()))
    try:
        for shop, age in (("a", 2), ("a", 25), ("b", 1)):
            event = dict(id=uuid4().hex, at=(store._now() - timedelta(hours=age)).isoformat(), shop=shop)
            activity._write(db, event)
        assert [e["shop"] for e in activity.recent(db)] == ["b", "a"]
        assert [e["shop"] for e in activity.recent(db, "a")] == ["a"]
    finally:
        db.db.close()


def test_reset_requires_studio_operator_and_current_account_snapshot(admin, counter):
    from app.platform import usage

    path = "/api/studio/usage/reset"
    db = main.app.state.db
    with usage.measure("translate", {"json": {"input": "hi", "model": "sarvam-translate:v1"}}):
        db.charge("qa", "testclient", 1500)
    user = admin.get("/api/studio/usage").json()["users"][0]
    payload = {"id": user["id"], **{k: user["allowance"][k] for k in ("day", "calls", "paise", "resets")}}
    assert counter.post(path, headers=HEADERS, json=payload).status_code in (404, 405)
    for headers in [
        {"X-Tinkili-Operator": "not-owner"}, {"X-Tinkili-Studio": "0"}, {"Sec-Fetch-Site": "cross-site"}
    ]:
        assert admin.post(path, headers=headers, json=payload).status_code == 403
    assert admin.post(path, headers={"X-Tinkili-Operator": ""}, json=payload).status_code == 401
    assert admin.post(path, json={**payload, "actor": "another"}).status_code == 422
    assert admin.post(path, json={**payload, "id": "0" * 16}).status_code == 409
    assert admin.post(path, json={**payload, "paise": 0}).status_code == 409
    assert admin.post(path, json={**payload, "id": "qa"}).status_code == 422
    result = admin.post(path, json=payload)
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    assert result.json()["lastResetBy"].startswith("op-")
    assert admin.post(path, json=payload).status_code == 409
    db.charge("qa", "testclient", 1500)
    assert admin.get("/api/studio/usage").json()["budget"]["usedPaise"] == 3000


def test_reset_accepts_fractional_paise_without_rounding_or_erasing_usage(admin):
    from app.platform import usage

    db = main.app.state.db
    with usage.measure("v2/chat/completions", {"json": {"model": "sarvam-105b"}}) as meter:
        db.charge("qa", "testclient", 7)
        meter.success({"usage": {"prompt_tokens": 211, "completion_tokens": 49}})
    before = admin.get("/api/studio/usage").json()
    user = before["users"][0]
    payload = {"id": user["id"], **{k: user["allowance"][k] for k in ("day", "calls", "paise", "resets")}}
    assert payload["paise"] == 0.3335
    path = "/api/studio/usage/reset"
    assert admin.post(path, json={**payload, "paise": 0.33}).status_code == 409
    assert admin.post(path, json={**payload, "paise": "0.3335"}).status_code == 422
    response = admin.post(path, json=payload)
    assert response.status_code == 200
    assert response.json()["calls"] == response.json()["paise"] == 0
    assert response.json()["resets"] == 1
    assert admin.post(path, json=payload).status_code == 409
    after = admin.get("/api/studio/usage").json()
    assert after["users"][0]["allowance"] == response.json()
    assert after["budget"] == before["budget"]
    assert after["totals"] == before["totals"]


def test_a_clarification_names_the_check_that_raised_it_without_the_request(counter, admin):
    sid = counter.get("/api/shop").json()["shopId"]
    asked = []
    for text in ("Received -2 milk", "Received 5 mystery widgets", "What are today's sales?"):
        r = counter.post("/api/plan", json={"revision": 0, "text": text})
        assert r.status_code == 200
        asked.append((r.json()["kind"], r.headers["x-tinkili-event"]))
    rows = {row["id"]: row for row in admin.get(EVENTS, params={"shop": sid}).json()["events"]}
    checks = [(kind, rows[event]["outcome"], rows[event].get("check")) for kind, event in asked]
    assert [c[:2] for c in checks] == [("clarify", "clarify")] * 2 + [("answer", "answer")]
    assert all(re.fullmatch(r"[a-z_]+\.[a-z_0-9]+:\d+", c[2]) for c in checks[:2]) and checks[2][2] is None
    assert checks[0][2] != checks[1][2]
    assert not any(word in json.dumps(list(rows.values())) for word in ("milk", "widgets", "mystery"))
