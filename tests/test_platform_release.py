"""Release bindings, data integrity and synthetic payment recovery without external I/O."""

import hmac
import json
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient

from app import main
from app.assistant.memory_key import signing_key
from app.orders import checkout, settlement, sweep
from app.platform import activity, administration, auth, snapshot, store
from ops import release


def test_release_secrets_and_owner_gate(tmp_path):
    cfg = tmp_path / "settings.json"
    settings = dict.fromkeys(release.REQUIRED, "test-cloud")
    cfg.write_text(json.dumps(settings))
    with pytest.raises(ValueError, match="persistent owners"):
        release.config(cfg, require_owners=True)
    cfg.write_text(json.dumps({**settings, "TINKILI_OWNER_EMAILS": "*@example.org"}))
    with pytest.raises(ValueError, match="OWNER_EMAILS"):
        release.config(cfg)
    cfg.write_text(json.dumps({**settings, "TINKILI_OWNER_EMAILS": "owner@example.org"}))
    checked = release.config(cfg, require_owners=True)
    args = release.command(checked, "4", "env", "3", memory_version="2", webhook_version="8")
    assert not any(a.startswith(("--set-secrets", "--remove-secrets")) for a in args)
    bindings = next(a for a in args if a.startswith("--update-secrets=")).split("=", 1)[1]
    assert set(bindings.split(",")) == {
        "TINKILI_MEMORY_KEY=tinkili-memory-key:2",
        "RAZORPAY_TEST_WEBHOOK_SECRET=tinkili-razorpay-test-webhook:8",
        "RAZORPAY_TEST_KEY_ID=tinkili-razorpay-test-id:3",
        "RAZORPAY_TEST_KEY_SECRET=tinkili-razorpay-test-secret:3",
        "SARVAM_API_KEY=tinkili-sarvam:4",
    }
    disabled = release.command(checked, "4", "env")
    assert any(a.startswith("--remove-secrets=") and "WEBHOOK_SECRET" in a for a in disabled)
    assert not any("TINKILI_MEMORY_KEY" in a for a in disabled)
    with pytest.raises(ValueError, match="requires"):
        release.command(checked, "4", "env", webhook_version="1")
    for key in ("memory_version", "webhook_version"):
        with pytest.raises(ValueError, match="numeric"):
            release.command(checked, "4", "env", "3", **{key: "latest"})


def test_direct_ingress_normalizes_mapped_network(monkeypatch):
    monkeypatch.setenv("K_SERVICE", "test")
    for address in (b"192.0.2.89", b"::ffff:192.0.2.89"):
        headers = [(b"x-forwarded-for", b"192.0.2.4, " + address)]
        assert auth._ip(Request({"type": "http", "headers": headers})) == "192.0.2.89"


def test_segment_integrity_and_expired_pagination(tmp_path):
    shop = "demo-" + "d" * 64
    raw = json.dumps({"items": ["x" * snapshot.MAX_BYTES]})
    docs = snapshot.encode(shop, {"content": raw})
    root = docs.pop(shop)
    next(iter(docs.values()))["content"] += b"unexpected"
    with pytest.raises(HTTPException) as err:
        snapshot.decode(shop, root, docs.get)
    assert err.value.status_code == 503
    db = store.SQLiteStore(tmp_path / "scans.sqlite")
    for expiry in (store._now() - timedelta(days=1), store._now() + timedelta(days=1)):
        page = list(db._hydrate([(shop, {**root, "expiresAt": expiry})]))
        assert len(page) == 1 and page[0][0] == shop
        assert page[0][1]["expiresAt"] <= store._now()


def test_sweep_releases_only_idle_holds_once(tmp_path):
    db = store.SQLiteStore(tmp_path / "reservations.sqlite")
    now = store._now()
    shop = "owner-" + "c" * 64
    old = dict(
        status="accepted",
        expiresAt=(now - timedelta(seconds=3)).isoformat(),
        items=[dict(item="sku", qty=1)],
    )
    orders = dict(
        held=old,
        checking=dict(old, verifying=dict(until=now.timestamp() + 90)),
        waiting=dict(old, status="requested"),
    )
    state = dict(products={"sku": {"reserved": 2}}, orders=orders, revision=0, pending={})
    db.transact(shop, lambda _: (state, None))
    assert sweep.run(db, now)["expired"] == 2
    assert sweep.run(db, now)["expired"] == 0
    result = db.transact(shop, lambda s: (s, s))
    assert result["products"]["sku"]["reserved"] == 1
    assert result["orders"]["checking"]["status"] == "accepted"
    assert result["revision"] == 2


def test_conflicting_provider_rows_never_release_stock(monkeypatch):
    paid = dict(
        id="pay_abcdef",
        order_id="order_example",
        status="captured",
        amount=123,
        currency="INR",
        captured=True,
    )
    for items in (
        [dict(paid, status="failed")],
        [paid, dict(paid, status="authorized", captured=False)],
        [dict(paid, amount=123.0)],
        [dict(paid, amount_refunded=None)],
        [paid, paid],
    ):
        monkeypatch.setattr(checkout, "_request", lambda path: dict(items=items, count=len(items)))
        with pytest.raises(HTTPException) as err:
            checkout.recover("order_example", 123)
        assert err.value.status_code == 409


def test_signed_callback_activity_has_no_identifiers(monkeypatch, tmp_path):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "shop.sqlite"))
    monkeypatch.setenv("RAZORPAY_TEST_KEY_ID", "rzp_test_fixture")
    monkeypatch.setenv("RAZORPAY_TEST_KEY_SECRET", uuid4().hex)
    secret = uuid4().hex
    monkeypatch.setenv("RAZORPAY_TEST_WEBHOOK_SECRET", secret)
    payment = dict(
        id="pay_" + uuid4().hex,
        order_id="order_" + uuid4().hex,
        status="captured",
        amount=123,
        currency="INR",
        captured=True,
    )
    raw = json.dumps(
        {"event": "payment.captured", "payload": {"payment": {"entity": payment}}}
    ).encode()
    sig = hmac.digest(secret.encode(), raw, "sha256").hex()
    shop, key = "owner-" + "f" * 64, uuid4().hex
    order = dict(checkout=dict(id=payment["order_id"]), status="accepted", total=123)
    endpoint = "/api/orders/webhook"
    with TestClient(main.app) as client:
        client.headers["content-type"] = "application/json"
        db = main.app.state.db
        state = dict(orders={key: order}, revision=0, pending={})
        db.transact(
            shop, lambda _: (state, None), related=settlement.route(shop, key, payment["order_id"])
        )
        assert client.post(endpoint, content=raw).status_code == 401
        for _ in range(2):
            client.post(
                endpoint, content=raw, headers={"x-razorpay-signature": sig}
            ).raise_for_status()
        events = activity.recent(db, shop, requests=True)
        assert [e["endpoint"] for e in events] == ["POST " + endpoint] * 2
        assert all(
            value not in json.dumps(events)
            for value in (key, payment["id"], payment["order_id"], sig)
        )
        assert db.transact(shop, lambda s: (s, s["revision"])) == 1


def test_studio_and_sweep_expand_segmented_roots_on_demand(tmp_path):
    db = store.SQLiteStore(tmp_path / "pages.sqlite")
    for letter in ("c", "d"):
        key = "owner-" + letter * 64
        state = dict(products={"sku": {"detail": "x" * snapshot.MAX_BYTES}}, revision=1)
        db.transact(key, lambda _: (state, None))
    assert all(snapshot.segmented(doc) for _, doc in db._shop_page("owner-", 2))
    first = administration.list_shops(db, limit=1)
    assert first["shops"][0]["productCount"] == 1
    second = administration.list_shops(db, cursor=first["nextCursor"], limit=1)
    assert second["nextCursor"] is None
    assert second["shops"][0]["id"] != first["shops"][0]["id"]
    assert not any(sweep.run(db, store._now()).values())


def test_cloud_shared_memory_key_survives_provider_rotation(monkeypatch):
    monkeypatch.setenv("K_SERVICE", "synthetic")
    key = uuid4().hex
    monkeypatch.setenv("TINKILI_MEMORY_KEY", key)
    assert signing_key(uuid4().hex) == signing_key(uuid4().hex) == key
    with pytest.raises(RuntimeError):
        signing_key(key)
    monkeypatch.setenv("TINKILI_MEMORY_KEY", key[:31])
    with pytest.raises(RuntimeError):
        signing_key(uuid4().hex)


def test_deploy_requires_shared_memory_key(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "preflight", lambda: None)
    monkeypatch.setattr(release.subprocess, "run", lambda *a, **k: pytest.fail("deployed"))
    cfg = tmp_path / "settings.json"
    cfg.write_text("{}")
    monkeypatch.setattr("sys.argv", ["release", "--config", str(cfg), "--deploy-to", "p"])
    with pytest.raises(SystemExit):
        release.main()
