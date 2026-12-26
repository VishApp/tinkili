from datetime import datetime, timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import main
from app.platform import auth
from app.shop.domain import IST

TODAY = datetime(2026, 12, 26, 11, 0, tzinfo=IST)
GREEN = {"X-Tinkili-Catalogue": "green"}
NILA = {"X-Tinkili-Catalogue": "nila"}
DAILY = {"X-Tinkili-Catalogue": "daily"}


@pytest.fixture
def clients(tmp_path, monkeypatch):
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "stores.sqlite3"))
    for key in ("K_SERVICE", "SARVAM_API_KEY", "RAZORPAY_TEST_KEY_ID", "RAZORPAY_TEST_KEY_SECRET"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(main, "now", lambda: TODAY)
    with TestClient(main.app) as keeper, TestClient(main.app) as visitor:
        yield keeper, visitor


def get(c, path, headers=None):
    return c.get("/api/" + path, headers=headers).raise_for_status().json()


def post(c, path, headers, **body):
    return c.post("/api/" + path, headers=headers, json=body).raise_for_status().json()


def stores(c):
    rows = get(c, "stores")
    assert len(rows) == len({row["key"] for row in rows})
    return {row["key"]: row for row in rows}


def product(data, item):
    return next(p for p in data["products"] if p["id"] == item)


def plan(c, headers, **action):
    rev = get(c, "shop", headers)["revision"]
    return post(c, "plan", headers, revision=rev, action=action)


def commit(c, headers, **action):
    review = plan(c, headers, **action)
    return post(c, "confirm", headers, token=review["token"])


def join(keeper, visitor, headers):
    target = get(keeper, "shop", headers)["shopId"]
    invite = post(keeper, "invite", headers)
    body = {"token": invite["token"]}
    assert keeper.post("/api/join", json=body).status_code == 409
    assert post(visitor, "join", None, **body) == {"shopId": target}
    return {"X-Tinkili-Shop": target}


def order(c, headers, item="milk", request_id=None):
    revision = get(c, "orders", headers)["revision"]
    data = post(
        c,
        "orders",
        headers,
        revision=revision,
        requestId=request_id or uuid4().hex,
        items=[{"item": item, "qty": 1}],
    )
    return data["orders"][0]


def test_directory_has_only_public_catalogues_and_distinct_sessions(clients):
    c, second = clients
    directory = stores(c)
    assert {key: row["name"] for key, row in directory.items()} == {
        "lakshmi": "Lakshmi Stores",
        "green": "Green Basket",
        "nila": "Nila Bakery",
        "daily": "Daily Mart",
    }
    assert get(c, "shop")["storeKey"] == "lakshmi"
    shop_ids, sessions = set(), set()
    for key, row in directory.items():
        headers = {"X-Tinkili-Catalogue": key}
        shop = get(c, "shop", headers)
        public = get(c, "orders", headers)
        assert set(row) == {"key", "name", "products", "active", "sessionId"}
        assert row["active"] == 0 and row["sessionId"] == public["sessionId"]
        assert all(
            set(p) - {"labels"} == {"id", "name", "unit", "price", "qty"} for p in row["products"]
        )
        assert row["products"] == public["products"]
        assert row["name"] == shop["storeName"] == public["store"]
        assert shop["storeKey"] == key and bool(shop["accounts"]) == (key == "lakshmi")
        other = get(second, "shop", headers)
        assert other["shopId"] != shop["shopId"]
        shop_ids.add(shop["shopId"])
        sessions.add(public["sessionId"])
    assert len(shop_ids) == len(sessions) == 4
    assert [product(directory[k], "milk")["price"] for k in ("lakshmi", "green", "daily")] == [
        28,
        30,
        26,
    ]
    assert product(directory["nila"], "cake")["name"] == "Plum cake"


def test_only_known_single_selectors_and_no_demo_directory_for_owners(clients, monkeypatch):
    c, _ = clients
    for key in ("", "unknown", "../green", "demo-" + "a" * 64, "green,daily"):
        headers = {"X-Tinkili-Catalogue": key}
        assert c.get("/api/shop", headers=headers).status_code == 403
    mixed = {**GREEN, "X-Tinkili-Shop": get(c, "shop", NILA)["shopId"]}
    assert c.get("/api/orders", headers=mixed).status_code == 403
    owner = auth.Principal("owner", "owner-private", False, "owner", "local")
    monkeypatch.setattr(auth, "_identify", lambda *_: owner)
    assert c.get("/api/stores").status_code == 403
    assert c.get("/api/shop", headers=GREEN).status_code == 403
    assert get(c, "shop")["storeKey"] is None


def test_review_commit_and_reset_are_scoped_to_branch_and_identity(clients):
    c, other = clients
    original = get(c, "shop", GREEN)
    review = plan(c, GREEN, type="product", item="milk", price=45)
    for client, headers in ((c, DAILY), (other, GREEN)):
        get(client, "shop", headers)
        res = client.post("/api/confirm", headers=headers, json={"token": review["token"]})
        assert res.status_code == 409
    sibling = commit(c, DAILY, type="product", item="milk", price=33)
    post(c, "confirm", GREEN, token=review["token"])
    assert product(stores(c)["green"], "milk")["price"] == 45
    assert product(stores(other)["green"], "milk")["price"] == 30
    reset = commit(c, GREEN, type="reset")
    for field in ("shopId", "storeName", "storeKey", "products", "accounts"):
        assert reset[field] == original[field]
    assert get(c, "shop", DAILY) == sibling


def test_customer_grants_are_per_branch_and_directory_hides_guest_orders(clients):
    keeper, guest = clients
    green = join(keeper, guest, GREEN)
    nila = {"X-Tinkili-Shop": get(keeper, "shop", NILA)["shopId"]}
    assert guest.get("/api/orders", headers=nila).status_code == 403
    assert guest.get("/api/stores", headers=green).status_code == 403
    assert guest.get("/api/shop", headers=green).status_code == 403
    assert guest.get("/api/orders?view=merchant", headers=green).status_code == 403
    assert get(guest, "orders", green)["store"] == "Green Basket"
    assert join(keeper, guest, NILA) == nila
    guest_order = order(guest, green)
    assert get(guest, "orders", nila)["orders"] == []
    assert get(keeper, "orders", GREEN)["orders"] == []
    assert get(keeper, "orders?view=merchant", GREEN)["orders"][0]["id"] == guest_order["id"]
    assert stores(keeper)["green"]["active"] == 0
    assert stores(guest)["green"]["active"] == 0
    commit(keeper, GREEN, type="reset")
    assert guest.get("/api/orders", headers=green).status_code == 403
    assert get(guest, "orders", nila)["store"] == "Nila Bakery"


def test_order_keys_reservations_and_expiry_are_per_store(clients, monkeypatch):
    c, _ = clients
    first = order(c, GREEN, request_id="same-request")
    second = order(c, DAILY, request_id="same-request")
    assert (first["total"], second["total"]) == (30, 26)
    assert first["id"] != second["id"]
    assert [stores(c)[key]["active"] for key in ("green", "daily", "lakshmi")] == [1, 1, 0]
    path = f"orders/{first['id']}/accept"
    body = {"revision": 1, "requestId": uuid4().hex}
    assert c.post("/api/" + path, headers=DAILY, json=body).status_code == 404
    post(c, path, GREEN, **body)
    directory = stores(c)
    assert product(directory["green"], "milk")["qty"] == 3
    assert product(directory["daily"], "milk")["qty"] == 14
    monkeypatch.setattr(main, "now", lambda: TODAY + timedelta(minutes=16))
    expired = stores(c)
    assert not any(row["active"] for row in expired.values())
    assert product(expired["green"], "milk")["qty"] == 4


def test_pickup_pin_and_revenue_stay_with_invited_branch(clients):
    keeper, guest = clients
    bakery = join(keeper, guest, NILA)
    initial = get(keeper, "shop")
    request = order(guest, bakery, item="bread")

    def step(action, **kwargs):
        c, headers = (guest, bakery) if action == "pay" else (keeper, NILA)
        revision = get(c, "orders", headers)["revision"]
        return post(
            c,
            f"orders/{request['id']}/{action}",
            headers,
            revision=revision,
            requestId=uuid4().hex,
            **kwargs,
        )["orders"][0]

    step("accept")
    pin = step("pay")["pin"]
    assert "pin" not in get(keeper, "orders?view=merchant", NILA)["orders"][0]
    assert plan(keeper, NILA, type="reset")["kind"] == "clarify"
    step("pack")
    step("ready")
    assert step("complete", pin=pin)["status"] == "completed"
    saved = get(keeper, "shop", NILA)
    assert saved["reports"]["day"]["pickupRevenue"] == request["total"] == 36
    assert any("Nila Bakery" in line for line in saved["history"][0]["lines"])
    assert product(stores(keeper)["nila"], "bread")["qty"] == 8
    assert "lastPickup" not in stores(keeper)["nila"]
    assert get(keeper, "shop") == initial


def test_photo_is_bound_to_selected_branch_in_directory_and_invites(clients):
    keeper, guest = clients
    green = join(keeper, guest, GREEN)
    daily = join(keeper, guest, DAILY)
    buf = BytesIO()
    Image.new("RGB", (14, 16), "teal").save(buf, format="JPEG")
    res = keeper.post(
        "/api/photos", headers=GREEN, files={"photo": ("milk.jpg", buf.getvalue(), "image/jpeg")}
    )
    key = res.raise_for_status().json()["id"]
    change = dict(type="product", item="milk", photo=key)
    assert plan(keeper, DAILY, **change)["kind"] == "clarify"
    commit(keeper, GREEN, **change)
    directory = stores(keeper)
    assert product(directory["green"], "milk")["photo"] == key
    assert "photo" not in product(directory["daily"], "milk")
    url = "/api/photos/" + key
    assert guest.get(url, headers=green).status_code == 200
    for c, headers in ((keeper, DAILY), (guest, daily), (guest, GREEN)):
        assert c.get(url, headers=headers).status_code == 404
    post(keeper, "disconnect", GREEN)
    assert guest.get(url, headers=green).status_code == 403
    assert get(guest, "orders", daily)["store"] == "Daily Mart"


def test_spoken_basket_and_quote_use_the_selected_catalogue(clients):
    c, _ = clients
    body = dict(text="2 kg tomatoes", lang="en-IN", revision=0)
    basket = post(c, "basket", GREEN, **body)
    assert basket == {"items": [{"item": "tomato", "qty": 2}]}
    assert post(c, "orders/quote", GREEN, revision=0, **basket)["total"] == 70
    assert c.post("/api/basket", headers=NILA, json=body).status_code == 422
    assert (
        c.post("/api/orders/quote", headers=NILA, json={"revision": 0, **basket}).status_code == 422
    )


def test_ambiguous_shop_headers_are_rejected(clients):
    c, _ = clients
    headers = [("X-Tinkili-Catalogue", "daily"), ("X-Tinkili-Catalogue", "green")]
    assert c.get("/api/shop", headers=headers).status_code == 403


@pytest.mark.parametrize(
    "headers,text,sku",
    [
        (GREEN, "1 kg tomato", "tomato"),
        (GREEN, "1 kg onion", "onion"),
        (GREEN, "1 dozen bananas", "banana"),
        (NILA, "1 bun", "bun"),
        (NILA, "1 cake", "cake"),
    ],
)
def test_public_product_names(clients, headers, text, sku):
    c, _ = clients
    result = post(c, "basket", headers, revision=0, text=text, lang="en-IN")
    assert result["items"] == [{"item": sku, "qty": 1}]


@pytest.mark.parametrize(
    "text,lang",
    [("2 milk and 1 bread", "en-IN"), ("രണ്ട് പാൽ ഒരു ബ്രെഡ്", "ml-IN"), ("दो दूध और एक ब्रेड", "hi-IN")],
)
def test_market_interprets_once_without_changing_any_shop(clients, text, lang, monkeypatch):
    from app.assistant import language

    c, _ = clients
    before = stores(c)
    called = []
    interpret = language.interpret

    def trace(text, lang, products, accounts, *args):
        called.append(text)
        assert not accounts
        assert all(set(p) == {"id", "name", "unit", "labels"} for p in products)
        assert sum(p["name"] == "Milk" for p in products) == 1
        return interpret(text, lang, products, accounts, *args)

    monkeypatch.setattr(language, "interpret", trace)
    data = post(c, "stores/list", None, text=text, lang=lang)
    assert len(called) == 1
    assert data["items"] == [
        {"item": "milk", "name": "Milk", "unit": "pack", "qty": 2},
        {"item": "bread", "name": "Bread", "unit": "loaf", "qty": 1},
    ]
    assert {s["key"]: s for s in data["stores"]} == before == stores(c)


def test_market_scoped_lists_and_non_order_requests(clients):
    c, visitor = clients
    green = join(c, visitor, GREEN)
    body = {"text": "2 milk", "lang": "en-IN"}
    for client, headers in [(visitor, green), (c, DAILY)]:
        assert client.post("/api/stores/list", headers=headers, json=body).status_code == 403
    for text in (
        "2 milk and 1 missing",
        "what is today's sales?",
        "1 milk cash",
        "reset",
        "0 milk",
    ):
        res = c.post("/api/stores/list", json={**body, "text": text})
        assert res.status_code == 422, (text, res.text)
    response = post(c, "stores/list", None, text="1 cake and 1 banana", lang="en-IN")
    assert [line["item"] for line in response["items"]] == ["cake", "banana"]


def test_buy_again_only_shows_completed_items_for_current_buyer(clients):
    c, other = clients
    purchase = order(c, DAILY)
    assert "lastPickup" not in stores(c)["daily"]
    pin = None
    for action in ("accept", "pay", "pack", "ready", "complete"):
        result = post(
            c,
            f"orders/{purchase['id']}/{action}",
            DAILY,
            requestId=uuid4().hex,
            revision=get(c, "orders", DAILY)["revision"],
            **({"pin": pin} if action == "complete" else {}),
        )
        if action == "pay":
            pin = result["orders"][0]["pin"]
    last = stores(c)["daily"]["lastPickup"]
    assert set(last) == {"at", "items"}
    assert last["items"] == [{"item": "milk", "unit": "pack", "name": "Milk", "qty": 1}]
    assert "lastPickup" not in stores(other)["daily"]
    assert "lastPickup" not in stores(c)["lakshmi"]


def test_search_labels_do_not_expose_private_shop_details(clients):
    owner, _ = clients
    commit(owner, GREEN, type="product", item="tomato", aliases=["private-note"], barcode="52938")
    public = product(stores(owner)["green"], "tomato")
    assert "tomato" in public["labels"]
    assert "private-note" not in str(public)
    assert "52938" not in str(public)
    commit(owner, GREEN, type="product", item="tomato", name="Custom harvest")
    renamed = product(stores(owner)["green"], "tomato")
    assert "labels" not in renamed
    assert renamed["name"] == "Custom harvest"
