import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.assistant import sarvam
from app.platform import activity, store, usage

SHOP = "demo-" + "a" * 64
OTHER = "owner-" + "b" * 64
UID = "private-account@example.com"
IP = "192.0.2.154"
LLM = "v2/chat/completions"
TEXT = "Today's confidential shop summary"


@pytest.fixture(params=["sqlite", "firestore"])
def db(request, monkeypatch, tmp_path):
    if request.param == "sqlite":
        return store.SQLiteStore(tmp_path / "usage.sqlite3")
    host = os.environ.get("TINKILI_TEST_EMULATOR")
    if not host:
        pytest.skip("Run with the local Firestore emulator.")
    assert re.fullmatch(r"127\.0\.0\.1:\d+", host)
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", host)
    monkeypatch.setattr(store, "LIMITS", "limits_" + uuid4().hex)
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import firestore

    client = firestore.Client(project="demo-tinkili", credentials=AnonymousCredentials())
    request.addfinalizer(client.close)
    return store.FirestoreStore(client)


def record(db, path=LLM, *, uid=UID, shop=SHOP, paise=7, success=True, tokens=None):
    payload = {"model": usage.MODELS[path], "text": TEXT, "input": TEXT}
    kwargs = {"json": payload}
    if path == "speech-to-text":
        kwargs = {"data": payload, "files": {"file": ("clip.wav", b"0" * (44 + 40000))}}
    token = activity.ACTIVE.set({})
    try:
        activity.identify(shop)
        with usage.measure(path, kwargs) as meter:
            db.charge(uid, IP, paise)
            if success:
                meter.success({"usage": tokens, "unrelated": TEXT})
    finally:
        activity.ACTIVE.reset(token)


def test_durable_receipts_count_retries_not_network_or_spend_duplicates(db):
    record(db, "speech-to-text")
    record(db, "translate", success=False)
    record(db, "translate")
    record(db, "text-to-speech", shop=OTHER)
    record(db, tokens={"prompt_tokens": 211, "completion_tokens": 48})
    record(db, uid="second", tokens={"prompt_tokens": True, "completion_tokens": 2})
    report = usage.report(db)
    assert report["totals"] == {
        "estimatedPaise": 28.551833,
        "calls": 6,
        "failed": 1,
        "pending": 0,
        "audioSeconds": 1.25,
        "characters": len(TEXT) * 3,
        "inputTokens": 211,
        "outputTokens": 48,
        "tokenReports": 1,
    }
    assert report["daily"][0]["coverage"] == "metered"
    assert report["budget"]["accountCount"] == 2
    assert report["budget"]["remainingPaise"] == store.DAILY_PAISE - 28.551833
    assert report["unattributed"] == {"calls": 0, "estimatedPaise": 0}
    assert len(report["models"]) == 4
    assert report["users"][0]["calls"] == 5 and report["users"][0]["shopIds"] == [SHOP, OTHER]
    assert report["shops"][0]["users"] == 2 and report["shops"][0]["id"] == SHOP
    dates = [d["date"] for d in report["daily"]]
    rows = list(usage._records(db, dates, store._now()))
    assert sum("-user-" in key for key, _, _ in rows) == 2
    data = json.dumps([report, rows])
    assert all(secret not in data for secret in (UID, IP, TEXT, "second", "unrelated", "clip.wav"))


def test_legacy_and_rejected_calls_do_not_invent_attribution(db, monkeypatch):
    monkeypatch.setattr(store, "DAILY_PAISE", 101)
    db.charge(UID, IP, 63)
    db.charge("legacy", IP, 31)
    record(db)
    with pytest.raises(HTTPException) as exc:
        record(db)
    assert exc.value.status_code == 429
    data = usage.report(db, days=7)
    assert data["totals"]["calls"] == 3 and data["totals"]["estimatedPaise"] == 101
    assert data["unattributed"] == {"calls": 2, "estimatedPaise": 94}
    assert data["budget"]["accountCount"] == 2 and data["budget"]["remainingPaise"] == 0
    assert len(data["users"]) == 1 and data["users"][0]["calls"] == 1
    assert [d["coverage"] for d in data["daily"]] == ["unknown"] * 6 + ["partial"]
    assert data["projectedMonthlyPaise"] is None


def test_ist_ranges_identity_expiry_and_pace_exclude_incomplete_dates(db, monkeypatch):
    now = datetime(2026, 12, 30, 18, 29, tzinfo=UTC)
    monkeypatch.setattr(store, "_now", lambda: now)
    record(db, paise=60)
    uid = usage.report(db)["users"][0]["id"]
    now += timedelta(minutes=1)
    record(db, paise=20)
    now += timedelta(days=1)
    assert usage.report(db)["budget"]["usedPaise"] == 0
    record(db, paise=100)
    data = usage.report(db, days=7)
    assert data["daily"][-1]["date"] == "2027-01-01"
    assert [d["estimatedPaise"] for d in data["daily"][-3:]] == [60, 20, 100]
    assert data["users"][0]["id"] == uid and data["users"][0]["calls"] == 3
    assert data["observedDays"] == 1 and data["projectedMonthlyPaise"] == 20 * 31
    now += timedelta(days=27)
    assert usage.report(db, days=30)["totals"]["calls"] == 3
    now += timedelta(days=1)
    assert usage.report(db, days=30)["totals"]["calls"] == 2
    now += timedelta(days=2)
    assert not list(usage._records(db, [d["date"] for d in data["daily"]], now))


def test_concurrent_reservations_and_out_of_order_batch_completion(db):
    def reserve(i):
        receipts = []
        token = usage.RECEIPTS.set(receipts)
        try:
            record(db, success=i == 0)
        finally:
            usage.RECEIPTS.reset(token)
        return receipts

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(reserve, (0, 1))
    assert usage.report(db)["totals"]["pending"] == 2
    usage.flush(db, second)
    partial = usage.report(db)["totals"]
    assert partial["pending"] == 1 and partial["failed"] == 1
    usage.flush(db, second + first)
    totals = usage.report(db)["totals"]
    assert totals["calls"] == 2 and totals["failed"] == 1 and totals["pending"] == 0


def test_empty_and_invalid_windows(db):
    data = usage.report(db)
    assert data["totals"]["calls"] == 0 and data["users"] == []
    assert data["meteringSince"] is None and data["daily"][0]["coverage"] == "unknown"
    for days in (True, 0, 2, 31):
        with pytest.raises(HTTPException) as exc:
            usage.report(db, days)
        assert exc.value.status_code == 422


def test_voice_to_private_studio_with_provider_failure_and_recovery(tmp_path, monkeypatch):
    import io
    import wave
    from hashlib import sha256

    import httpx
    from fastapi.testclient import TestClient

    from app import main, studio

    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "api.sqlite"))
    monkeypatch.setenv("SARVAM_API_KEY", "test-voice")
    monkeypatch.setenv("STUDIO_AUDIENCE", "test-studio")
    monkeypatch.setenv("STUDIO_OPERATOR", sha256(b"operator").hexdigest())
    monkeypatch.setattr(
        studio.id_token,
        "verify_oauth2_token",
        lambda token, *args, **kwargs: {"sub": token, "email_verified": True},
    )
    statuses = iter([503, 200])

    def upstream(url, **kwargs):
        assert url.endswith("/speech-to-text")
        return httpx.Response(
            next(statuses),
            request=httpx.Request("POST", url),
            json={"transcript": TEXT, "language_code": "ml-IN"},
        )

    monkeypatch.setattr(sarvam.httpx, "post", upstream)
    clip = io.BytesIO()
    with wave.open(clip, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        out.writeframes(bytes(16000))
    files = {"audio": ("clip.wav", clip.getvalue())}
    path = "/api/studio/usage"
    with TestClient(main.app) as client:
        shop = client.get("/api/shop").json()["shopId"]
        assert client.get(path).status_code == 404
        assert client.post("/api/voice", files=files).status_code == 200
        monkeypatch.setattr(studio.app.state, "db", main.app.state.db, raising=False)
        admin = TestClient(studio.app, headers={"X-Tinkili-Studio": "1"})
        try:
            assert admin.get(path).status_code == 401
            assert admin.get(path, headers={"X-Tinkili-Operator": "other"}).status_code == 403
            admin.headers["X-Tinkili-Operator"] = "operator"
            assert admin.get(path + "?days=365").status_code == 422
            response = admin.get(path + "?days=7")
            assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
            data = response.json()
            assert data["models"][0]["model"] == "saaras:v4"
            assert data["totals"]["calls"] == 2 and data["totals"]["estimatedPaise"] == 1.408333
            assert data["totals"]["failed"] == 1 and data["totals"]["pending"] == 0
            assert data["totals"]["audioSeconds"] == 1 and data["shops"][0]["id"] == shop
            events = admin.get("/api/studio/activity").json()["events"]
            assert [e["calls"] for e in events] == [2]
            assert [p["httpStatus"] for p in events[0]["providers"]] == [503, 200]
            assert not any(k in json.dumps([events, data]) for k in (TEXT, "test-voice", "-user-"))
        finally:
            admin.close()


def reset(db, user):
    current = user["allowance"]
    return usage.reset_account(
        db, user["id"], current["day"], current["calls"], current["paise"], current["resets"], "op-test"
    )


@pytest.mark.parametrize("cap", ["UID_CALLS", "UID_PAISE"])
def test_account_reset_releases_both_limits_but_keeps_history_and_other_users(db, monkeypatch, cap):
    monkeypatch.setattr(store, cap, 2 if cap == "UID_CALLS" else 14)
    db.charge(UID, IP, 7)
    record(db, paise=7)
    record(db, uid="other", paise=7)
    record(db, uid="other", paise=7)
    with pytest.raises(HTTPException) as blocked:
        record(db)
    assert usage.account_id(UID) in blocked.value.detail and UID not in blocked.value.detail
    data = usage.report(db, days=30)
    user = next(row for row in data["users"] if row["id"] == usage.account_id(UID))
    assert user["calls"] == 1
    assert user["allowance"]["calls"] == 2 and user["allowance"]["paise"] == 14
    fresh = reset(db, user)
    assert fresh["calls"] == fresh["paise"] == 0 and fresh["resets"] == 1
    assert fresh["lastResetBy"] == "op-test"
    for key in ("totals", "daily", "budget", "unattributed", "shops", "models"):
        assert usage.report(db, days=30)[key] == data[key]
    with pytest.raises(HTTPException) as stale:
        reset(db, user)
    assert stale.value.status_code == 409
    with pytest.raises(HTTPException) as other:
        record(db, uid="other")
    assert other.value.headers["X-Tinkili-Limit"] == "account"
    record(db)
    record(db)
    with pytest.raises(HTTPException):
        record(db)
    after = usage.report(db)
    assert after["totals"]["calls"] == 6 and after["totals"]["estimatedPaise"] == 42
    assert after["unattributed"] == {"calls": 1, "estimatedPaise": 7}
    again = next(row for row in after["users"] if row["id"] == user["id"])
    assert again["allowance"]["calls"] == 2 and again["allowance"]["paise"] == 14
    assert reset(db, again)["resets"] == 2


@pytest.mark.parametrize(("cap", "scope"), [
    ("IP_CALLS", "network"), ("IP_PAISE", "network"), ("DAILY_PAISE", "service"),
])
def test_reset_does_not_unlock_shared_limits(db, monkeypatch, cap, scope):
    monkeypatch.setattr(store, cap, 1 if cap == "IP_CALLS" else 7)
    record(db)
    reset(db, usage.report(db)["users"][0])
    with pytest.raises(HTTPException) as denied:
        record(db)
    assert denied.value.headers["X-Tinkili-Limit"] == scope
    assert usage.report(db)["totals"]["calls"] == 1


def test_single_winner_reset_preserves_pending_receipts_and_expires_at_midnight(db, monkeypatch):
    now = datetime(2026, 12, 26, 18, 29, tzinfo=UTC)
    monkeypatch.setattr(store, "_now", lambda: now)
    receipts = []
    token = usage.RECEIPTS.set(receipts)
    try:
        record(db, success=False)
    finally:
        usage.RECEIPTS.reset(token)
    user = usage.report(db)["users"][0]

    def attempt(_):
        try:
            reset(db, user)
            return 200
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == [200, 409]
    usage.flush(db, receipts)
    after = usage.report(db)["users"][0]
    assert after["pending"] == 0 and after["failed"] == 1 and after["allowance"]["resets"] == 1
    with pytest.raises(HTTPException):
        reset(db, after)
    record(db)
    before_midnight = usage.report(db)["users"][0]
    now += timedelta(minutes=1)
    with pytest.raises(HTTPException) as old:
        reset(db, before_midnight)
    assert old.value.status_code == 409
    assert "allowance" not in usage.report(db, days=7)["users"][0]
    record(db)
    fresh = usage.report(db, days=7)["users"][0]
    assert fresh["calls"] == 3 and fresh["allowance"]["calls"] == 1
    assert fresh["allowance"]["resets"] == 0


def test_reconcile_cached_tokens_once_even_after_reset(db):
    receipts = []
    batch = usage.RECEIPTS.set(receipts)
    try:
        record(db, paise=30, tokens={"prompt_tokens": 1000, "completion_tokens": 100,
                                     "prompt_tokens_details": {"cached_tokens": 800}})
    finally:
        usage.RECEIPTS.reset(batch)
    user = usage.report(db)["users"][0]
    assert user["estimatedPaise"] == 30
    reset(db, user)
    record(db, paise=8)
    usage.flush(db, receipts + receipts)
    report = usage.report(db)
    assert report["users"][0]["allowance"]["paise"] == 8
    assert report["budget"]["usedPaise"] == 8.47
    assert report["daily"][0]["coverage"] == "metered"
    assert report["unattributed"] == {"calls": 0, "estimatedPaise": 0}


def test_grants_rebalance_and_account_cannot_drain_another_shop(db, monkeypatch):
    monkeypatch.setattr(store, "DAILY_PAISE", 150)
    monkeypatch.setattr(store, "SHOP_PAISE", 80)
    record(db, paise=60)
    with pytest.raises(HTTPException) as exc:
        record(db, uid="user-2", paise=21)
    assert exc.value.headers["X-Tinkili-Limit"] == "shop"
    record(db, uid="user-2", shop=OTHER, paise=75)
    record(db, uid="user-3", paise=15)
    with pytest.raises(HTTPException) as exc:
        record(db, uid="user-4", paise=1)
    assert exc.value.headers["X-Tinkili-Limit"] == "service"
    report = usage.report(db)
    assert report["budget"]["usedPaise"] == 150
    assert report["totals"]["calls"] == 3
    assert report["budget"]["remainingPaise"] == 0


def test_per_minute_uid_network_limit_and_refill(db, monkeypatch):
    from app.platform import throttle

    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    monkeypatch.setattr(throttle, "PER_MINUTE", (2, 3))
    throttle.take(db, UID, IP)
    throttle.take(db, UID, IP)
    with pytest.raises(HTTPException) as exc:
        throttle.take(db, UID, "another-ip")
    assert exc.value.headers == {"Retry-After": "30", "X-Tinkili-Rate-Limit": "account"}
    throttle.take(db, "second", IP)
    with pytest.raises(HTTPException) as exc:
        throttle.take(db, "third", IP)
    assert exc.value.headers == {"Retry-After": "20", "X-Tinkili-Rate-Limit": "network"}
    now += timedelta(seconds=30)
    throttle.take(db, UID, IP)
    assert usage.report(db)["budget"]["usedPaise"] == 0


def test_http_retry_is_bounded_and_circuit_denies_new_charges(db, monkeypatch):
    import httpx

    monkeypatch.setattr(sarvam, "_breakers", {})
    pauses = []
    monkeypatch.setattr(sarvam.time, "sleep", pauses.append)

    def throttled(url, **kwargs):
        return httpx.Response(429, request=httpx.Request("POST", url),
                              headers={"Retry-After": "1"}, json={"private": TEXT})

    monkeypatch.setattr(sarvam.httpx, "post", throttled)
    for _ in range(3):
        with pytest.raises(ValueError, match="busy"):
            sarvam.post(LLM, "key", lambda n: db.charge(UID, IP, n), 5,
                        json={"model": usage.MODELS[LLM]})
    assert pauses == [1, 1]
    report = usage.report(db)
    assert report["totals"]["failed"] == 4
    assert report["totals"]["estimatedPaise"] == 20
    assert TEXT not in json.dumps(report)


def test_two_studio_pages_keep_equal_timestamp_events_distinct(db, monkeypatch):
    monkeypatch.setattr(activity, "COLLECTION", "activity_" + uuid4().hex)
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    for i in range(4):
        activity._write(db, dict(id=f"{i:032x}", requestAt=now.isoformat(), shop=SHOP))
    now += timedelta(days=4)
    assert not activity.recent(db, requests=True)
    page = activity.recent(db, requests=True, days=7, limit=2)
    following = activity.recent(db, requests=True, days=7, limit=2, cursor=page[-1]["id"])
    assert [int(row["id"], 16) for row in page + following] == [3, 2, 1, 0]
    now += timedelta(days=27)
    assert not activity.recent(db, requests=True, days=30)


def test_concurrent_shop_budgets_never_exceed_global_grants(db, monkeypatch):
    monkeypatch.setattr(store, "DAILY_PAISE", 90)

    def reserve(index):
        try:
            record(db, uid=f"participant-{index}", shop=SHOP if index % 2 else OTHER, paise=30)
            return 200
        except HTTPException as error:
            assert error.headers["X-Tinkili-Limit"] == "service"
            return error.status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(reserve, range(5))) == [200, 200, 200, 429, 429]
    report = usage.report(db)
    assert report["budget"]["usedPaise"] == 90
    assert report["budget"]["remainingPaise"] == 0
    assert report["totals"]["calls"] == 3
    assert report["totals"]["pending"] == 0
