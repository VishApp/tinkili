from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main
from app.platform import invites


@pytest.fixture
def visitors(tmp_path, monkeypatch):
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "visitors.sqlite3"))
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with (
        TestClient(main.app) as keeper,
        TestClient(main.app) as first,
        TestClient(main.app) as other,
    ):
        for c in (keeper, first, other):
            assert c.get("/api/shop").status_code == 200
        yield keeper, first, other


def issue(c):
    return c.post("/api/invite", json={}).json()


def join(c, data):
    return c.post("/api/join", json={"token": data["token"]})


def test_invite_single_use_and_no_cross_shop_read(visitors):
    keeper, first, other = visitors
    token = issue(keeper)
    shop = keeper.get("/api/shop").json()["shopId"]
    assert token["token"].startswith(shop + ".")
    assert join(keeper, token).status_code == 409
    assert join(first, token).status_code == 200
    assert join(other, token).status_code == 403
    first.headers.update({"X-Tinkili-Shop": shop})
    other.headers.update({"X-Tinkili-Shop": shop})
    assert first.get("/api/orders").status_code == 200
    assert other.get("/api/orders").status_code == 403
    assert first.post("/api/invite", json={}).status_code == 403
    assert other.post("/api/disconnect", json={}).status_code == 403
    new = issue(keeper)
    assert new["connected"]
    other.headers.pop("X-Tinkili-Shop")
    assert join(other, new).status_code == 200
    other.headers.update({"X-Tinkili-Shop": shop})
    assert first.get("/api/orders").json()["customer"] == "Guest 1"
    assert other.get("/api/orders").json()["customer"] == "Guest 2"
    assert issue(keeper)["connected"] == 2
    assert keeper.post("/api/cancel-invite", json={}).status_code == 200
    assert first.post("/api/cancel-invite", json={}).status_code == 403
    assert other.post("/api/disconnect", json={}).status_code == 200
    assert other.get("/api/orders").status_code == 403
    assert first.get("/api/orders").status_code == 200
    assert keeper.post("/api/disconnect", json={}).status_code == 200
    assert first.get("/api/orders").status_code == 403


def test_expired_replaced_and_cancelled_link(visitors, monkeypatch):
    keeper, first, _ = visitors
    old = issue(keeper)
    new = issue(keeper)
    assert join(first, old).status_code == 403
    original = invites.time.time()
    monkeypatch.setattr(invites, "time", SimpleNamespace(time=lambda: original + 601))
    assert join(first, new).status_code == 403
    token = issue(keeper)
    keeper.post("/api/disconnect", json={})
    assert join(first, token).status_code == 403


def test_concurrent_redemption_has_one_winner(visitors):
    keeper, first, other = visitors
    token = issue(keeper)
    with ThreadPoolExecutor(max_workers=2) as pool:
        status = [r.status_code for r in pool.map(lambda c: join(c, token), [first, other])]
    assert sorted(status) == [200, 403]
