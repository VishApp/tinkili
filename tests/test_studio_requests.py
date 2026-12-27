"""Studio can diagnose request paths, timing and actual measurements without payloads."""

import json
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main, studio
from app.assistant import encoder, retrieval, sarvam, semantics
from app.platform import activity, store

ROUTE = "/api/studio/requests"


@pytest.fixture
def clients(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "performance.sqlite"))
    monkeypatch.setenv("TINKILI_INTERPRETER", "semantic")
    if not (encoder.ROOT / "model_quantized.onnx").exists():
        monkeypatch.setattr(retrieval, "shortlist", semantics.candidates)
    monkeypatch.setenv("SARVAM_API_KEY", "isolated-private-secret")
    monkeypatch.setenv("STUDIO_OPERATOR", sha256(b"operator").hexdigest())
    monkeypatch.setenv("STUDIO_AUDIENCE", "private")
    monkeypatch.setattr(
        studio.id_token,
        "verify_oauth2_token",
        lambda token, *args, **kwargs: {"sub": token, "email_verified": True},
    )
    with TestClient(main.app) as buyer:
        monkeypatch.setattr(studio.app.state, "db", main.app.state.db, raising=False)
        admin = TestClient(studio.app, headers={"X-Tinkili-Studio": "1"})
        yield buyer, admin
        admin.close()


def test_only_private_studio_gets_route_templates_and_no_personal_data(clients):
    buyer, admin = clients
    assert buyer.get(ROUTE).status_code == 404
    assert admin.get(ROUTE).status_code == 401
    assert admin.get(ROUTE, headers={"X-Tinkili-Operator": "wrong"}).status_code == 403
    admin.headers["X-Tinkili-Operator"] = "operator"
    buyer.get("/api/health").raise_for_status()
    buyer.get("/api/config").raise_for_status()
    assert (
        buyer.get("/api/orders", headers={"X-Tinkili-Shop": "demo-" + "e" * 64}).status_code == 403
    )
    buyer.get("/api/nonexistent/secret-path")
    board = buyer.get("/api/orders?private=secret-query").raise_for_status()
    token = uuid4().hex
    missing = buyer.post(
        f"/api/orders/{token}/cancel", json=dict(revision=0, requestId=uuid4().hex)
    )
    assert missing.status_code == 404
    response = admin.get(ROUTE).raise_for_status()
    assert response.headers["cache-control"] == "no-store"
    events = response.json()["requests"]
    assert [e["endpoint"] for e in events] == [
        "POST /api/orders/{order_id}/{action}",
        "GET /api/orders",
    ]
    assert [e["status"] for e in events] == [404, 200]
    assert events[1]["id"] == board.headers["x-tinkili-event"]
    assert events[0]["outcome"] == "error" and all(e["ms"] >= 0 for e in events)
    assert all("shop" not in e for e in events)
    assert not any(
        x in response.text for x in (token, "secret-path", "secret-query", "private-secret")
    )
    assert admin.get("/api/studio/activity").json()["events"] == []


def test_real_meter_reports_received_tokens_separately_from_estimates_and_http_errors(
    clients, monkeypatch
):
    buyer, admin = clients
    admin.headers["X-Tinkili-Operator"] = "operator"
    statuses = iter([503, 200])

    def provider(url, **kwargs):
        result = {
            "intent": "basket",
            "items": [{"name": "Bread", "unit": "loaf", "source": "2 bread"}],
        }
        return httpx.Response(
            next(statuses),
            request=httpx.Request("POST", url),
            json={
                "usage": {
                    "prompt_tokens": 123,
                    "completion_tokens": 17,
                    "personal": "ignore-the-payload",
                },
                "choices": [{"message": {"content": json.dumps(result)}}],
            },
        )

    monkeypatch.setattr(sarvam.httpx, "post", provider)
    body = dict(lang="en-IN", revision=0, text="Please pop 2 bread into my basket")
    buyer.post("/api/basket", json=body).raise_for_status()
    buyer.get("/api/stores").raise_for_status()
    rows = admin.get(ROUTE).json()["requests"]
    assert [r["calls"] for r in rows] == [0, 2]
    failed, success = rows[1]["providers"]
    assert failed["httpStatus"] == 503 and success["attempt"] == 2
    assert success["status"] == "success" and success["model"] == "sarvam-105b"
    assert (success["inputTokens"], success["outputTokens"]) == (123, 17)
    assert failed["status"] == "failed" and "inputTokens" not in failed
    assert success["ms"] >= 0 and failed["ms"] >= 0
    assert rows[1]["estimatedPaise"] > 0 and "actualPaise" not in rows[1]
    assert "ignore-the-payload" not in json.dumps(rows) and "bread" not in json.dumps(rows)
    agent = admin.get("/api/studio/activity").json()["events"]
    assert [r["id"] for r in agent] == [r["id"] for r in rows[1:]]
    assert agent[0]["providers"] == [failed, success]
    usage = admin.get("/api/studio/usage").json()["totals"]
    assert usage["inputTokens"] == 123 and usage["calls"] == 2 and usage["failed"] == 1


def test_request_and_agent_windows_are_independent_and_expire(clients):
    db = main.app.state.db
    now = store._now()
    activity._write(db, {"id": "agent", "at": now.isoformat(), "requestAt": now.isoformat()})
    activity._write(db, {"id": "old", "requestAt": (now - timedelta(hours=25)).isoformat()})
    for n in range(201):
        activity._write(
            db, {"id": str(n), "requestAt": (now + timedelta(seconds=n + 1)).isoformat()}
        )
    assert len(activity.recent(db, requests=True)) == 200
    assert activity.recent(db, requests=True)[-1]["id"] == "1"
    assert [r["id"] for r in activity.recent(db)] == ["agent"]


def test_shop_learning_is_scoped_aggregate_only_and_excludes_expired_examples(clients, monkeypatch):
    buyer, admin = clients
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    sid = buyer.get("/api/shop").json()["shopId"]
    other = buyer.get("/api/shop", headers={"X-Tinkili-Catalogue": "green"}).json()["shopId"]
    endpoint = "/api/studio/learning"
    assert buyer.get(endpoint, params={"shop": sid}).status_code == 404
    assert admin.get(endpoint, params={"shop": sid}).status_code == 401
    admin.headers["X-Tinkili-Operator"] = "operator"
    assert admin.get(endpoint, params={"shop": "invalid"}).status_code == 422
    assert admin.get(endpoint, params={"shop": "demo-" + "f" * 64}).status_code == 404

    def sample(label, seconds=300):
        return {"label": label, "until": now.timestamp() + seconds, "embedding": "private-vector"}

    def prepare(state):
        state["orders"] = {
            key: {"items": [dict(item=k) for k in skus], "status": status}
            for key, skus, status in (
                ("first", ["bread", "rice", "milk"], "completed"),
                ("second", ["milk", "bread"], "completed"),
                ("third", ["tea", "bread"], "declined"),
            )
        }
        state["intentModels"] = {
            "secret-owner": {"examples": [sample("receive"), sample("sale", 0), sample("buy")]},
            "another-owner": {
                "examples": [sample("receive"), sample("sale"), sample("private-label")]
            },
        }
        return state, None

    main.app.state.db.transact(sid, prepare)
    result = admin.get(endpoint, params={"shop": sid}).raise_for_status()
    assert result.headers["cache-control"] == "no-store"
    assert result.json() == {
        "skus": 7,
        "relatedPairs": 3,
        "activeExamples": {"receive": 2, "sale": 1, "buy": 1},
    }
    assert admin.get(endpoint, params={"shop": other}).json() == {
        "skus": 6,
        "relatedPairs": 0,
        "activeExamples": {"receive": 0, "sale": 0, "buy": 0},
    }
    now += timedelta(minutes=5)
    assert sum(admin.get(endpoint, params={"shop": sid}).json()["activeExamples"].values()) == 0
    now += timedelta(days=1)
    assert admin.get(endpoint, params={"shop": sid}).status_code == 404


def test_signed_gateway_routes_match_private_studio():
    from app.studio import app
    from ops.studio import READ_ONLY, WRITABLE

    def paths(method):
        return {
            r.path for r in app.routes
            if r.path.startswith("/api/studio/") and method in r.methods
        }

    assert WRITABLE == paths("POST")
    assert READ_ONLY == paths("GET") - WRITABLE
    assert not READ_ONLY & WRITABLE


def test_studio_multi_page_archive_tied_timestamps_and_expiration(clients, monkeypatch):
    _, admin = clients
    admin.headers["X-Tinkili-Operator"] = "operator"
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    for n in range(202):
        activity._write(main.app.state.db, dict(id=f"{n:032x}", requestAt=now.isoformat()))
    now += timedelta(days=2)
    assert admin.get(ROUTE).json()["requests"] == []
    first = admin.get(ROUTE, params={"days": 7}).json()
    second = admin.get(ROUTE, params={"days": 7, "cursor": first["nextCursor"]}).json()
    assert len(first["requests"]) == 200 and len(second["requests"]) == 2
    assert len({r["id"] for r in first["requests"] + second["requests"]}) == 202
    assert second["nextCursor"] is None
    assert admin.get(ROUTE, params={"days": 31}).status_code == 422
    now += timedelta(days=29)
    assert admin.get(ROUTE, params={"days": 30}).json()["requests"] == []


def test_requests_without_ai_are_limited_before_processing(clients, monkeypatch):
    from app.platform import throttle

    buyer, admin = clients
    buyer.get("/api/shop").raise_for_status()
    monkeypatch.setattr(throttle, "PER_MINUTE", (2, 10))
    admin.headers["X-Tinkili-Operator"] = "operator"
    for _ in range(2):
        assert buyer.post("/api/basket", json={}).status_code == 422
    blocked = buyer.post("/api/plan", json={"revision": 0, "text": "stock"})
    assert blocked.status_code == 429
    assert blocked.headers["X-Tinkili-Rate-Limit"] == "account"
    assert admin.get(ROUTE).json()["requests"][0]["outcome"] == "limited"
    assert admin.get("/api/studio/usage").json()["totals"]["calls"] == 0
