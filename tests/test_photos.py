import os
import re
from datetime import timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import main
from app.platform import auth, store
from app.shop import photos

EMULATOR = os.environ.get("TINKILI_TEST_EMULATOR")


@pytest.fixture(params=["sqlite", "firestore"] if EMULATOR else ["sqlite"])
def clients(request, tmp_path, monkeypatch):
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "photos.sqlite3"))
    for name in ("K_SERVICE", "SARVAM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    if request.param == "firestore":
        assert re.fullmatch(r"127\.0\.0\.1:\d+", EMULATOR)
        monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", EMULATOR)
        from google.auth.credentials import AnonymousCredentials
        from google.cloud import firestore

        client = firestore.Client(project="demo-tinkili", credentials=AnonymousCredentials())
        request.addfinalizer(client.close)
        monkeypatch.setattr(store, "SHOPS", "shops_" + uuid4().hex)
        monkeypatch.setattr(store, "LIMITS", "limits_" + uuid4().hex)
        monkeypatch.setattr(store, "make_store", lambda: store.FirestoreStore(client))
    with TestClient(main.app) as keeper, TestClient(main.app) as other:
        for c in (keeper, other):
            assert c.get("/api/shop").status_code == 200
        yield keeper, other


def jpeg(size=(40, 24)):
    out = BytesIO()
    exif = Image.Exif()
    exif[274] = 6
    exif[270] = "private description"
    Image.new("RGB", size, "orange").save(out, "JPEG", exif=exif)
    return out.getvalue()


def upload(c, data=None, mime="image/jpeg"):
    return c.post(
        "/api/photos", files={"photo": ("product.jpg", jpeg() if data is None else data, mime)}
    )


def image(c, key):
    return c.get("/api/photos/" + key)


def plan(c, **details):
    revision = c.get("/api/shop").json()["revision"]
    action = {"type": "product", **details}
    res = c.post("/api/plan", json={"action": action, "revision": revision})
    assert res.status_code == 200
    return res.json()


def confirm(c, review):
    assert review["kind"] == "review"
    res = c.post("/api/confirm", json={"token": review["token"]})
    assert res.status_code == 200
    return res.json()


def test_private_until_confirmed_and_metadata_stripped(clients):
    keeper, other = clients
    key = upload(keeper, jpeg() + b"trailing secret").json()["id"]
    assert re.fullmatch("[0-9a-f]{32}", key)
    assert image(keeper, key).status_code == 404
    review = plan(keeper, item="milk", photo=key)
    assert "Add product photo" in review["lines"]
    assert image(keeper, key).status_code == 404
    saved = confirm(keeper, review)
    assert saved == confirm(keeper, review)
    assert next(p for p in saved["products"] if p["id"] == "milk")["photo"] == key
    res = image(keeper, key)
    assert res.status_code == 200 and res.headers["content-type"] == "image/jpeg"
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert "camera=(self)" in res.headers["permissions-policy"]
    assert "blob:" in res.headers["content-security-policy"].split("img-src ")[1].split(";")[0]
    assert b"private description" not in res.content and b"trailing secret" not in res.content
    with Image.open(BytesIO(res.content)) as cleaned:
        assert not cleaned.getexif() and cleaned.size == (24, 40)
    assert image(other, key).status_code == 404
    assert plan(other, item="milk", photo=key)["kind"] == "clarify"
    keeper.headers.update({"X-Tinkili-Catalogue": "green"})
    assert image(keeper, key).status_code == 404
    assert plan(keeper, item="milk", photo=key)["kind"] == "clarify"


def test_invite_required_and_access_revoked(clients):
    keeper, customer = clients
    shop = keeper.get("/api/shop").json()["shopId"]
    key = upload(keeper).json()["id"]
    confirm(keeper, plan(keeper, item="bread", photo=key))
    branch = {"X-Tinkili-Shop": shop}
    assert customer.get("/api/photos/" + key, headers=branch).status_code == 403
    invite = keeper.post("/api/invite", json={}).json()
    assert customer.post("/api/join", json={"token": invite["token"]}).status_code == 200
    customer.headers.update(branch)
    products = customer.get("/api/orders").json()["products"]
    assert next(p for p in products if p["id"] == "bread")["photo"] == key
    assert image(customer, key).content == image(keeper, key).content
    assert upload(customer).status_code == 403
    assert keeper.post("/api/disconnect", json={}).status_code == 200
    assert image(customer, key).status_code == 403


def test_replace_remove_keep_and_undo(clients):
    keeper, _ = clients
    first, second = [upload(keeper).json()["id"] for _ in range(2)]
    confirm(keeper, plan(keeper, item="bread", photo=first))
    confirm(keeper, plan(keeper, item="bread", price=51))
    assert image(keeper, first).status_code == 200
    change = plan(keeper, item="bread", photo=second)
    assert "Replace product photo" in change["lines"]
    confirm(keeper, change)
    assert image(keeper, first).status_code == 404
    assert image(keeper, second).status_code == 200
    remove = plan(keeper, item="bread", photo=None)
    assert "Remove product photo" in remove["lines"]
    confirm(keeper, remove)
    assert image(keeper, second).status_code == 404
    confirm(keeper, plan(keeper, type="undo"))
    assert image(keeper, second).status_code == 200
    confirm(keeper, plan(keeper, type="reset"))
    assert image(keeper, second).status_code == 404


def test_expiry_during_review_rolls_back(clients, monkeypatch):
    keeper, _ = clients
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    key = upload(keeper).json()["id"]
    before = keeper.get("/api/shop").json()
    review = plan(keeper, item="bread", photo=key, price=99)
    now += photos.STAGING + timedelta(seconds=1)
    assert keeper.post("/api/confirm", json={"token": review["token"]}).status_code == 409
    assert keeper.get("/api/shop").json() == before
    assert plan(keeper, item="bread", photo=key)["kind"] == "clarify"


def test_demo_bytes_are_separate_and_expire_with_the_shop(clients, monkeypatch):
    keeper, _ = clients
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    shop_id = keeper.get("/api/shop").json()["shopId"]
    key = upload(keeper).json()["id"]
    keys = [shop_id, photos._key(shop_id, key)]

    def records():
        return main.app.state.db._atomic(store.SHOPS, keys, lambda rows: (rows, rows))

    shop, staged = records()
    assert key not in shop["content"]
    assert staged["expiresAt"] < shop["expiresAt"]
    confirm(keeper, plan(keeper, item="milk", photo=key))
    updated, saved = records()
    assert key in updated["content"] and isinstance(saved["content"], bytes)
    assert saved["expiresAt"] == updated["expiresAt"] == shop["expiresAt"]
    now = shop["expiresAt"] + timedelta(seconds=1)
    assert records() == [None, None]


def test_persistent_owner_and_undo_lifetime(clients, monkeypatch):
    keeper, _ = clients
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    owner = auth.Principal("alice", "owner-alice", False, "owner", "local")
    monkeypatch.setattr(auth, "_identify", lambda *_: owner)
    key = upload(keeper).json()["id"]
    confirm(keeper, plan(keeper, name="Lime", price=5, qty=8, photo=key))
    now += timedelta(days=2)
    assert image(keeper, key).status_code == 200
    confirm(keeper, plan(keeper, item="Lime", photo=None))
    now += timedelta(days=2)
    confirm(keeper, plan(keeper, type="undo"))
    assert image(keeper, key).status_code == 200
    confirm(keeper, plan(keeper, item="Lime", photo=None))
    confirm(keeper, plan(keeper, item="Lime", price=6))
    now += timedelta(days=1)
    assert plan(keeper, item="Lime", photo=key)["kind"] == "clarify"


def test_forgery_limits_and_invalid_images(clients, monkeypatch):
    keeper, _ = clients
    for key in ("../escape", "0" * 32, True, [], {}, ""):
        review = plan(keeper, item="milk", photo=key)
        assert review["kind"] == "clarify" and "token" not in review
    assert image(keeper, "invalid").status_code == 404
    assert upload(keeper, mime="image/png").status_code == 415
    assert upload(keeper, b"not a JPEG").status_code == 422
    assert upload(keeper, jpeg()[:-80]).status_code == 422
    assert upload(keeper, jpeg((1281, 10))).status_code == 422
    assert upload(keeper, bytes(photos.MAX_BYTES + 1)).status_code == 413
    assert upload(keeper, bytes(photos.MAX_BYTES + 9000)).status_code == 413
    assert upload(keeper, jpeg((1280, 1280))).status_code == 200
    monkeypatch.setattr(photos, "DAILY_LIMITS", (4, 100, 100))
    blocked = upload(keeper)
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0
