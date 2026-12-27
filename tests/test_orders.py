from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.orders import checkout
from app.orders import lifecycle as orders
from app.platform import auth
from app.shop.domain import IST

TODAY = datetime(2026, 12, 26, 15, 0, tzinfo=IST)
BASKET = [{"item": "milk", "qty": 2}, {"item": "bread", "qty": 1}]
API = "/api/orders"


@pytest.fixture
def client(tmp_path, monkeypatch):
    for key in ("K_SERVICE", "SARVAM_API_KEY", "RAZORPAY_TEST_KEY_ID", "RAZORPAY_TEST_KEY_SECRET"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "orders.sqlite"))
    monkeypatch.setattr(main, "now", lambda: TODAY)
    with TestClient(main.app) as c:
        assert c.get("/api/shop").status_code == 200
        yield c


def board(c, view="shopper"):
    response = c.get(API, params={"view": view})
    assert response.status_code == 200, response.text
    return response.json()


def shop(c):
    response = c.get("/api/shop")
    assert response.status_code == 200
    return response.json()


def milk(data):
    return next(p for p in data["products"] if p["id"] == "milk")


def body(c, **fields):
    return dict(revision=board(c)["revision"], requestId=uuid4().hex, **fields)


def post(c, url, data, status=200):
    result = c.post(url, json=data)
    assert result.status_code == status, result.text
    return result.json()


def create(c, items=BASKET):
    return post(c, API, body(c, items=items))["orders"][0]["id"]


def step(c, key, action, status=200, **fields):
    return post(c, f"{API}/{key}/{action}", body(c, **fields), status)


def counter(c, action):
    return post(c, "/api/plan", {"revision": shop(c)["revision"], "action": action})


def commit(c, action):
    review = counter(c, action)
    assert review["kind"] == "review", review
    return post(c, "/api/confirm", {"token": review["token"]})


def test_quote_create_accept_and_pickup_once(client):
    c = client
    original = shop(c)
    before = board(c)
    assert before["store"] == "Lakshmi Stores"
    assert before["customer"] == "Guest " + before["sessionId"][:6].upper()
    assert before["canSimulate"] and not before["checkoutEnabled"]
    assert set(milk(before)) == {"id", "name", "unit", "price", "qty", "labels"}
    assert "പാൽ" in milk(before)["labels"]
    quoted = post(c, API + "/quote", {"items": BASKET, "revision": 0})
    assert quoted["total"] == 96 and quoted["items"][0]["price"] == 28
    assert shop(c) == original and board(c) == before
    req = body(c, items=BASKET)
    board1 = post(c, API, req)
    assert board1 == post(c, API, req)
    key = board1["orders"][0]["id"]
    assert milk(shop(c))["qty"] == 9
    pre = counter(c, {"type": "sale", "items": [{"item": "milk", "qty": 9}]})
    accepted = step(c, key, "accept")
    assert accepted["orders"][0]["status"] == "accepted"
    assert "pin" not in accepted["orders"][0]
    stock = milk(shop(c))
    assert (stock["qty"], stock["reserved"], stock["expired"]) == (7, 2, 0)
    assert sum(b["qty"] for b in stock["batches"]) == 9
    post(c, "/api/confirm", {"token": pre["token"]}, 409)
    assert counter(c, {"type": "sale", "items": [{"item": "milk", "qty": 8}]})["kind"] == "clarify"
    assert counter(c, {"type": "product", "item": "milk", "qty": 0})["kind"] == "clarify"
    commit(c, {"type": "product", "item": "milk", "price": 45})
    assert milk(board(c))["price"] == 45
    payment = body(c)
    paid = post(c, f"{API}/{key}/pay", payment)
    assert paid == post(c, f"{API}/{key}/pay", payment)
    pin = paid["orders"][0]["pin"]
    assert len(pin) == 4 and pin.isdecimal()
    assert "pin" not in board(c, "merchant")["orders"][0]
    assert "orders" not in shop(c)
    assert shop(c)["reports"]["day"]["revenue"] == 0
    assert counter(c, {"type": "reset"})["kind"] == "clarify"
    step(c, key, "pack")
    step(c, key, "ready")
    complete = body(c, pin=pin)
    url = f"{API}/{key}/complete"
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: post(c, url, complete), range(12)))
    assert all(r == results[0] for r in results)
    assert results[0]["orders"][0]["status"] == "completed"
    assert "pin" not in board(c)["orders"][0]
    assert "pin" not in results[0]["orders"][0]
    step(c, key, "complete", status=409, pin=pin)
    current = shop(c)
    assert milk(current)["qty"] == 7 and milk(current)["reserved"] == 0
    assert sum(b["qty"] for b in milk(current)["batches"]) == 7
    report = current["reports"]["day"]
    assert [
        report[k] for k in ("sales", "revenue", "profit", "online", "pickups", "pickupRevenue")
    ] == [1, 96, 17, 96, 1, 96]
    assert report["cash"] == report["upi"] == report["credit"] == 0
    assert not current["canUndo"] and counter(c, {"type": "undo"})["kind"] == "clarify"
    assert current["accounts"] == original["accounts"]
    commit(c, {"type": "sale", "items": [{"item": "milk", "qty": 1}]})
    restored = commit(c, {"type": "undo"})
    assert restored["reports"]["day"] == report and milk(restored)["qty"] == 7


@pytest.mark.parametrize(
    "extra",
    [
        {"total": 1},
        {"customer": "Ravi"},
        {"status": "paid"},
        {"items": []},
        {"items": [BASKET[0], BASKET[0]]},
        {"items": [{"item": "milk", "qty": 0}]},
        {"items": [{"item": "milk", "qty": True}]},
        {"items": [{"item": "milk", "qty": 1, "price": 1}]},
        {"items": [{"item": "fake", "qty": 1}]},
        {"items": [{"item": "milk", "qty": 1.5}]},
    ],
)
def test_basket_forbids_client_pricing_and_malformed_lines(client, extra):
    data = {"revision": 0, "items": BASKET, **extra}
    post(client, API + "/quote", data, 422)
    post(client, API, {**data, "requestId": uuid4().hex}, 422)
    assert not board(client)["orders"]


def test_fresh_revision_required_and_same_key_conflicts(client):
    c = client
    first = body(c, items=BASKET)
    submitted = post(c, API, first)
    post(c, API, {**first, "items": [BASKET[0]]}, 409)
    post(c, API, {**first, "requestId": uuid4().hex}, 409)
    key = submitted["orders"][0]["id"]
    commit(c, {"type": "product", "item": "milk", "price": 40})
    step(c, key, "accept", 409)
    step(c, key, "decline")
    assert milk(shop(c))["qty"] == 9
    assert len(board(c)["orders"]) == 1
    assert not shop(c)["reports"]["day"]["sales"]


def test_competing_reservations_and_counter_sales(client):
    c = client
    basket = [{"item": "milk", "qty": 7}]
    first, second = create(c, basket), create(c, basket)
    rev = board(c)["revision"]

    def accept(key):
        return c.post(
            f"{API}/{key}/accept", json={"revision": rev, "requestId": uuid4().hex}
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(accept, [first, second])) == [200, 409]
    state = board(c)
    refused = next(o for o in state["orders"] if o["status"] == "requested")
    approved = next(o for o in state["orders"] if o["status"] == "accepted")
    step(c, refused["id"], "accept", 409)
    assert milk(state)["qty"] == 2
    commit(c, {"type": "sale", "items": [{"item": "milk", "qty": 2}]})
    assert milk(shop(c))["qty"] == 0
    step(c, approved["id"], "cancel")
    assert milk(shop(c))["qty"] == 7
    assert not shop(c)["canUndo"]
    step(c, refused["id"], "accept")
    assert milk(shop(c))["qty"] == 0


def test_expiry_releases_only_unpaid_reservations(client, monkeypatch):
    c = client
    create(c)
    second = create(c)
    third = create(c)
    step(c, second, "accept")
    step(c, third, "accept")
    step(c, third, "pay")
    assert milk(shop(c))["qty"] == 5
    monkeypatch.setattr(main, "now", lambda: TODAY + timedelta(minutes=16))
    assert milk(shop(c))["qty"] == 7
    assert [o["status"] for o in board(c)["orders"]] == ["paid", "expired", "expired"]
    step(c, second, "pay", 409)
    step(c, third, "cancel", 409)
    assert milk(shop(c))["reserved"] == 2


def test_pin_lock_is_persisted_and_wrong_retry_is_idempotent(client, monkeypatch):
    c = client
    key = create(c)
    for action in ("accept", "pay", "pack", "ready"):
        step(c, key, action)
    pin = board(c)["orders"][0]["pin"]
    wrong = "0000" if pin != "0000" else "9999"
    url = f"{API}/{key}/complete"
    for left in reversed(range(orders.PIN_TRIES)):
        data = body(c, pin=wrong)
        assert post(c, url, data, 422) == post(c, url, data, 422)
        assert board(c)["orders"][0]["attemptsLeft"] == left
    step(c, key, "complete", 429, pin=pin)
    assert not shop(c)["reports"]["day"]["sales"]
    monkeypatch.setattr(main, "now", lambda: TODAY + timedelta(minutes=6))
    assert board(c)["orders"][0]["attemptsLeft"] == orders.PIN_TRIES
    step(c, key, "complete", pin=pin)
    assert shop(c)["reports"]["day"]["sales"] == 1


def test_unlinked_and_revoked_clients_and_owner_isolation(client):
    merchant = client
    with TestClient(main.app) as buyer:
        assert board(buyer)["sessionId"] != board(merchant)["sessionId"]
        target = shop(merchant)["shopId"]
        token = post(merchant, "/api/invite", {})["token"]
        assert post(buyer, "/api/join", {"token": token}) == {"shopId": target}
        buyer.headers.update({"X-Tinkili-Shop": target})
        basket = {"revision": 0, "text": "2 milk, 1 bread", "lang": "en-IN"}
        assert post(buyer, "/api/basket", basket) == {"items": BASKET}
        key = create(buyer)
        assert board(merchant, "merchant")["orders"][0]["id"] == key
        assert buyer.get(API + "?view=merchant").status_code == 403
        assert buyer.get("/api/shop").status_code == 403
        for endpoint, data in [
            ("/api/plan", {"revision": 1, "text": "2 milk"}),
            ("/api/confirm", {"token": "a" * 24}),
            ("/api/pickup-preview", {"revision": 1, "item": "milk", "lang": "en"}),
        ]:
            post(buyer, endpoint, data, 403)
        for action in orders.MERCHANT_ACTIONS:
            step(buyer, key, action, 403)
        step(merchant, key, "accept")
        paid = step(buyer, key, "pay")
        assert paid["orders"][0]["pin"] and "pin" not in board(merchant, "merchant")["orders"][0]
        post(merchant, "/api/disconnect", {})
        assert buyer.get(API).status_code == 403
        post(buyer, "/api/basket", basket, 403)
        response = buyer.post("/api/voice", files={"audio": ("input.wav", b"dummy", "audio/wav")})
        assert response.status_code == 403
        post(buyer, API + "/quote", {"revision": 3, "items": BASKET}, 403)
        buyer.headers.pop("X-Tinkili-Shop")
        assert not board(buyer)["orders"]
        step(buyer, key, "accept", 404)
    main.app.dependency_overrides[auth.identify] = lambda: auth.Principal(
        "owner", "owner-x", False, "owner", "local"
    )
    try:
        assert merchant.get(API).status_code == 403
        post(merchant, "/api/basket", basket, 403)
        post(merchant, API, {"revision": 0, "requestId": uuid4().hex, "items": BASKET}, 403)
        assert not shop(merchant)["products"]
    finally:
        main.app.dependency_overrides.pop(auth.identify)


def test_checkout_guard_concurrency_and_verification_retry(client, monkeypatch):
    import hmac
    import secrets

    import httpx

    c = client
    token = secrets.token_hex(16)
    monkeypatch.setenv("RAZORPAY_TEST_KEY_ID", "rzp_test_providerQA")
    monkeypatch.setenv("RAZORPAY_TEST_KEY_SECRET", token)
    entered, resume = Event(), Event()
    status, calls = {"captured": False}, []
    provider_id, payment_id = "order_provider123", "pay_confirm123"

    def provider(method, url, **kwargs):
        req = httpx.Request(method, url)
        assert kwargs["auth"] == ("rzp_test_providerQA", token)
        calls.append((method, url))
        if method == "POST":
            assert url.endswith("/orders")
            assert kwargs["json"]["notes"]["tinkili_order"] == key
            assert kwargs["json"]["amount"] == 9600
            entered.set()
            assert resume.wait(4)
            data = {"id": provider_id, "amount": 9600, "currency": "INR"}
        else:
            assert url.endswith("/payments/" + payment_id)
            data = {
                "order_id": provider_id,
                "id": payment_id,
                "amount": 9600,
                "currency": "INR",
                "status": "captured" if status["captured"] else "authorized",
                **status,
            }
        return httpx.Response(200, request=req, json=data)

    monkeypatch.setattr(checkout.httpx, "request", provider)
    key = create(c)
    url = f"{API}/{key}"
    step(c, key, "checkout", 409)
    step(c, key, "accept")
    assert board(c)["checkoutEnabled"] and not board(c)["canSimulate"]
    step(c, key, "pay", 403)
    new = body(c)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(post, c, url + "/checkout", new)
        assert entered.wait(4)
        try:
            post(c, url + "/checkout", new, 409)
            step(c, key, "cancel", 409)
        finally:
            resume.set()
        created = first.result()
    assert created == {
        "id": provider_id,
        "amount": 9600,
        "currency": "INR",
        "keyId": "rzp_test_providerQA",
    }
    assert post(c, url + "/checkout", new) == step(c, key, "checkout") == created
    assert len(calls) == 1
    signature = hmac.digest(token.encode(), f"{provider_id}|{payment_id}".encode(), "sha256").hex()
    verification = body(
        c,
        razorpay_order_id=provider_id,
        razorpay_payment_id=payment_id,
        razorpay_signature=signature,
    )
    post(c, url + "/verify", {**verification, "razorpay_order_id": "order_different"}, 409)
    post(c, url + "/verify", {**verification, "razorpay_signature": "0" * 64}, 422)
    assert len(calls) == 1
    post(c, url + "/verify", verification, 409)
    assert board(c)["orders"][0]["status"] == "accepted"
    commit(c, {"type": "sale", "items": [{"item": "eggs", "qty": 1}]})
    status["captured"] = True
    assert verification["revision"] < board(c)["revision"]
    paid = post(c, url + "/verify", verification)
    assert post(c, url + "/verify", verification) == paid
    assert len(calls) == 3
    assert paid["orders"][0]["status"] == "paid" and paid["orders"][0]["paymentId"] == payment_id
    merchant_view = board(c, "merchant")
    assert "paymentId" not in merchant_view["orders"][0]
    for private in (signature, token, provider_id, payment_id):
        assert private not in str(merchant_view)
    step(c, key, "pack")
    step(c, key, "ready")
    step(c, key, "complete", pin=paid["orders"][0]["pin"])
    assert shop(c)["reports"]["day"]["online"] == 96


def test_cloud_without_keys_never_simulates_payment(client, monkeypatch):
    c = client
    key = create(c)
    step(c, key, "accept")
    target = shop(c)["shopId"]
    principal = auth.Principal(target.removeprefix("demo-"), target, True, "judge", "local")
    main.app.dependency_overrides[auth.identify] = lambda: principal
    monkeypatch.setattr(auth, "config", lambda: {"mode": "cloud"})
    try:
        assert not board(c)["canSimulate"]
        step(c, key, "pay", 403)
        step(c, key, "checkout", 503)
        assert board(c)["orders"][0]["status"] == "accepted"
    finally:
        main.app.dependency_overrides.pop(auth.identify)


def test_orders_cannot_jump_steps_or_expose_early_pin(client):
    c = client
    key = create(c)
    for action in ("pay", "ready", "pack", "complete"):
        step(c, key, action, 409)
    step(c, key, "accept")
    for action in ("accept", "decline", "pack", "ready", "complete"):
        step(c, key, action, 409)
    step(c, key, "cancel")
    step(c, key, "pay", 409)
    assert milk(shop(c))["reserved"] == 0
    assert "pin" not in board(c)["orders"][0]


def test_shelf_life_and_expiry_across_midnight(client, monkeypatch):
    c = client
    commit(c, {"type": "receive", "item": "milk", "qty": 1, "expiry": TODAY.date().isoformat()})
    assert milk(shop(c))["qty"] == 10
    assert milk(board(c))["qty"] == 9
    key = create(c, [{"item": "milk", "qty": 9}])
    step(c, key, "accept")
    paid = step(c, key, "pay")
    assert milk(shop(c))["qty"] == 1
    monkeypatch.setattr(main, "now", lambda: TODAY + timedelta(hours=10))
    assert milk(shop(c))["expired"] == 1 and milk(shop(c))["reserved"] == 9
    step(c, key, "pack")
    step(c, key, "ready")
    step(c, key, "complete", pin=paid["orders"][0]["pin"])
    assert shop(c)["reports"]["day"]["online"] == 252
    assert milk(shop(c))["expired"] == 1 and milk(shop(c))["qty"] == 0


@pytest.mark.parametrize(
    "lang,text",
    [
        ("en-IN", "2 milk and 1 bread"),
        ("en-IN", "Can I get two milk and one bread?"),
        ("hi-IN", "मुझे दो पैकेट दूध और एक ब्रेड चाहिए"),
        ("hinglish", "mujhe do doodh aur ek bread de do"),
        ("ml-IN", "രണ്ട് പാക്കറ്റ് പാലും ഒരു ബ്രെഡും വേണം"),
        ("ml-IN", "എനിക്ക് രണ്ട് പാലും ഒരു ബ്രെഡും തരാമോ?"),
    ],
)
def test_basket_is_read_only_and_understands_local_orders(client, lang, text):
    before = shop(client)
    lines = post(client, "/api/basket", {"revision": 0, "text": text, "lang": lang})
    assert lines == {"items": BASKET}
    assert before == shop(client) and board(client)["orders"] == []


@pytest.mark.parametrize(
    "text",
    [
        "what is the price of milk?",
        "who owes me",
        "Asha paid ₹60",
        "add 2 milk, bread",
        "2 milk and 1 mystery",
        "2 milk on credit",
        "2 milk, 1 bread for Asha",
        "2 coconut oil 1L",
        "1 milk, 2 milk",
        "add 1 milk by UPI",
        "undo",
        "confirm",
    ],
)
def test_basket_disallows_merchant_actions_uncertain_packs_and_incomplete_orders(client, text):
    before = shop(client)
    post(client, "/api/basket", {"revision": 0, "text": text, "lang": "en"}, 422)
    assert before == shop(client) and not board(client)["orders"]


def test_shopper_basket_checks_current_availability_not_bare_inventory(client):
    key = create(client)
    step(client, key, "accept")
    request = {"revision": 2, "text": "8 milk", "lang": "en"}
    post(client, "/api/basket", request, 409)
    step(client, key, "cancel")
    post(client, "/api/basket", request, 409)
    assert post(client, "/api/basket", {**request, "revision": 3}) == {
        "items": [{"item": "milk", "qty": 8}]
    }


def test_basket_hides_private_catalogue_and_rechecks_revision_after_parsing(client, monkeypatch):
    from app.orders import basket

    public = [
        dict(id=p["id"], name=p["name"], unit=p["unit"], labels=p.get("labels", []))
        for p in board(client)["products"]
    ]

    def parse(text, code, products, accounts, key, charge):
        assert accounts == []
        assert products == public
        create(client)
        return {"type": "sale", "items": BASKET}

    monkeypatch.setattr(basket.language, "interpret", parse)
    post(client, "/api/basket", {"revision": 0, "text": "2 milk", "lang": "en"}, 409)
    assert shop(client)["reports"]["day"]["sales"] == 0


def test_new_invitee_cannot_inherit_previous_buyers_orders_or_pin(client):
    merchant = client
    target = shop(merchant)["shopId"]

    def link(c):
        token = post(merchant, "/api/invite", {})["token"]
        post(c, "/api/join", {"token": token})
        c.headers.update({"X-Tinkili-Shop": target})

    with TestClient(main.app) as first, TestClient(main.app) as second:
        link(first)
        key = create(first)
        step(merchant, key, "accept")
        assert not board(merchant)["orders"]
        step(merchant, key, "cancel", 404)
        step(first, key, "pay")
        second_key = create(first)
        step(merchant, second_key, "accept")
        link(second)
        assert len(board(first)["orders"]) == 2
        assert not board(second)["orders"]
        for action in ("pay", "cancel", "checkout"):
            step(second, second_key, action, 404)
        inbox = board(merchant, "merchant")["orders"]
        assert len(inbox) == 2 and all("pin" not in o and "buyer" not in o for o in inbox)
        third_key = create(second)
        assert [o["id"] for o in board(second)["orders"]] == [third_key]
        assert len(board(first)["orders"]) == 2
        assert [o["customer"] for o in board(merchant, "merchant")["orders"]] == [
            "Guest 2",
            "Guest 1",
            "Guest 1",
        ]
        post(first, "/api/disconnect", {})
        assert first.get(API).status_code == 403
        first.headers.pop("X-Tinkili-Shop")
        link(first)
        assert board(first)["orders"][1]["pin"]


def test_reset_disconnects_linked_customers_and_invalidates_unused_link(client):
    with TestClient(main.app) as first, TestClient(main.app) as second:
        token = post(client, "/api/invite", {})["token"]
        result = post(first, "/api/join", {"token": token})
        first.headers.update({"X-Tinkili-Shop": result["shopId"]})
        assert board(first)["customer"] == "Guest 1"
        unused = post(client, "/api/invite", {})["token"]
        commit(client, {"type": "reset"})
        assert first.get(API).status_code == 403
        post(second, "/api/join", {"token": unused}, 403)
        assert not shop(client)["hasBuyers"]


@pytest.mark.parametrize("captured", [True, False])
def test_recovery_after_checkout_without_browser_receipt(client, monkeypatch, captured):
    c = client
    key = create(c)
    step(c, key, "accept")
    monkeypatch.setenv("RAZORPAY_TEST_KEY_ID", "rzp_test_providerQA")
    monkeypatch.setenv("RAZORPAY_TEST_KEY_SECRET", uuid4().hex)
    rows = []

    def provider(path, body=None):
        if path == "orders":
            assert body["amount"] == 9600
            return {"id": "order_recover123", "amount": 9600, "currency": "INR"}
        assert path == "orders/order_recover123/payments"
        return {"count": len(rows), "items": rows}

    monkeypatch.setattr(checkout, "_request", provider)
    monkeypatch.setattr(main, "now", lambda: TODAY + timedelta(minutes=12))
    step(c, key, "checkout")
    assert counter(c, {"type": "reset"})["kind"] == "clarify"
    assert board(c)["orders"][0]["paymentPending"]
    monkeypatch.setattr(main, "now", lambda: TODAY + timedelta(minutes=17))
    step(c, key, "reconcile", 409)
    step(c, key, "reconcile", 429)
    monkeypatch.setattr(main, "now", lambda: TODAY + timedelta(minutes=28))
    rows.append(dict(order_id="order_recover123", id="pay_recover123", status="authorized"))
    assert not board(c)["orders"][0]["canResume"]
    step(c, key, "reconcile", 429)
    assert milk(board(c))["qty"] == 7
    monkeypatch.setattr(main, "now", lambda: TODAY + timedelta(minutes=29))
    if captured:
        rows[0].update(amount=9600, currency="INR", captured=True, status="captured")
    else:
        rows.clear()
    order = board(c, "merchant")["orders"][0]
    assert "pin" not in order and "paymentId" not in order
    assert order["status"] == ("paid" if captured else "expired")
    assert milk(board(c))["qty"] == (7 if captured else 9)
    assert step(c, key, "reconcile")["orders"][0] == board(c)["orders"][0]
    if captured:
        assert board(c)["orders"][0]["paymentId"] == "pay_recover123"
        assert board(c)["orders"][0]["pin"]


def test_latest_sales_question_survives_new_order_but_edits_still_need_review(client):
    initial = shop(client)["revision"]
    key = create(client)
    step(client, key, "accept")
    for text, value in [("Can you brief me about today's sales?", "₹0"), ("Milk price", "₹28")]:
        result = post(client, "/api/plan", {"revision": initial, "text": text})
        assert result["kind"] == "answer" and value in str(result["lines"])
        assert "token" not in result
    post(client, "/api/plan", {"revision": initial, "text": "2 milk"}, 409)
    assert not shop(client)["reports"]["day"]["sales"]
    for route, fields in [
        ("/api/basket", {"text": "2 milk", "lang": "en"}),
        (API + "/quote", {"items": BASKET}),
    ]:
        response = client.post(route, json={"revision": initial, **fields})
        assert (
            response.status_code == 409 and response.headers.get("x-tinkili-refresh") == "catalogue"
        )
    bad = client.post(API, json={"revision": initial, "items": BASKET, "requestId": uuid4().hex})
    assert bad.status_code == 409 and "x-tinkili-refresh" not in bad.headers


def test_milk_packet_question_counts_only_completed_sales(client):
    def sold(text="Today how many packets of milk we have sold?", context=None):
        before = shop(client)["revision"]
        result = post(client, "/api/plan", {"revision": before, "text": text, "context": context})
        assert result["kind"] == "answer" and "token" not in result, result
        assert shop(client)["revision"] == before
        return result["insight"]["sold"]

    assert sold() == 0
    step(client, create(client), "cancel")
    assert sold() == 0
    key = create(client)
    step(client, key, "accept")
    pin = step(client, key, "pay")["orders"][0]["pin"]
    assert sold() == 0
    step(client, key, "pack")
    step(client, key, "ready")
    assert sold() == 0
    step(client, key, "complete", pin=pin)
    assert sold() == 2
    commit(client, {"type": "sale", "items": [{"item": "milk", "qty": 1}]})
    context = {"kind": "sales", "period": "day"}
    summary = post(client, "/api/plan", {
        "revision": shop(client)["revision"], "text": "Today what are the sales?"
    })
    assert summary["title"] == "Today · 2 bills"
    for question in (
        "How many milk packets did we sell today?",
        "Today how many milk packet got sold",
        "Today, how many milk packets got sold?",
        "How many packets of milk are sold today?",
        "Milk packets sold today?",
        "Milk sales today?",
        "What were milk sales today?",
        "Tell me about milk sales for today",
    ):
        assert sold(question, context) == 3
    assert sold("Today how many bread loaves got sold?", context) == 1
    assert sold("आज दूध के कितने पैकेट बिके?") == 3
    assert sold("ഇന്ന് എത്ര പാൽ പാക്കറ്റ് വിറ്റു?") == 3
    assert sold("What about last week?", {"kind": "units", "period": "day", "item": "milk"}) == 75
    commit(client, {"type": "undo"})
    assert sold() == 2
    assert sold("How many loaves of bread did we sell today?") == 1
    for question in (
        "How many packets of milk and bread did we sell?",
        "How many packets of milk did we sell yesterday?",
        "How many 750ml milk packets did we sell?",
        "How many oat milk packets did we sell?",
        "Today how many meat packet got sold?",
        "Milk and bread sales today?",
        "How many milk packets got sold on credit?",
        "How many milk packets did we sell for cash?",
    ):
        result = post(client, "/api/plan", {"revision": shop(client)["revision"], "text": question})
        assert result["kind"] == "clarify" and "token" not in result


def test_recommendations_and_profit_follow_ups_are_read_only(client):
    revision = shop(client)["revision"]
    advice = post(client, "/api/plan", {"revision": revision, "text": "How can I improve sales?"})
    assert advice["kind"] == "answer" and "token" not in advice
    assert "Coconut oil 1L" in advice["lines"][0] and "5 recorded requests" in advice["lines"][0]
    assert not any("Asha" in line or "Ravi" in line for line in advice["lines"])
    trend = post(client, "/api/plan", {
        "revision": revision,
        "text": "What about the last 7 days?",
        "context": {"kind": "sales", "period": "month", "metric": "profit"},
    })
    assert trend["insight"]["metric"] == "profit" and trend["period"] == "week"
    assert shop(client)["revision"] == revision


@pytest.mark.parametrize("question,period", [
    ("पिछले 7 दिन", "week"), ("पिछले 30 दिन", "month"),
    ("കഴിഞ്ഞ 7 ദിവസം", "week"), ("കഴിഞ്ഞ 30 ദിവസം", "month"),
])
def test_day_count_followup_keeps_period_and_product(client, question, period):
    result = post(client, "/api/plan", {
        "revision": 0, "text": question,
        "context": {"kind": "units", "item": "milk", "period": "day"},
    })
    assert result["period"] == period and result["insight"]["item"] == "milk"


def test_followup_stock_is_scoped_but_general_sales_are_not(client):
    result = post(client, "/api/plan", {
        "revision": 0, "text": "How many do we have in stock?",
        "context": {"kind": "units", "item": "milk", "period": "day"},
    })
    assert len(result["lines"]) == 1 and result["lines"][0].startswith("Milk")
    week = post(client, "/api/plan", {"revision": 0, "text": "How much did we sell this week?"})
    assert week["period"] == "week" and week["insight"]["kind"] == "sales"


def test_order_questions_follow_the_event_date_and_leave_the_counter_alone(client, monkeypatch):
    draft = {"type": "sale", "items": [{"item": "tea", "qty": 1}]}

    def ask(text, context=None, **extra):
        before = shop(client)
        data = dict(text=text, revision=0, context=context, draft=draft, **extra)
        result = post(client, "/api/plan", data)
        assert result["kind"] == "answer" and result["context"]["kind"].startswith("order_"), result
        # Installed counters only recognise the original four tabs and missing-item requests.
        assert "tab" not in result
        assert "token" not in result and "action" not in result
        assert shop(client) == before
        return result

    key = create(client)
    step(client, key, "accept")
    pin = step(client, key, "pay")["orders"][0]["pin"]
    assert ask("How many orders do I need to pack?")["title"] == "To pack · 1"
    step(client, key, "pack")
    assert ask("How many orders are we packing?")["title"] == "Being packed · 1"
    assert ask("Today orders got packed.")["title"] == "Today · Orders packed · 0"
    # The order was received before midnight, then packed and collected after midnight.
    monkeypatch.setattr(main, "now", lambda: TODAY + timedelta(hours=10))
    payload = body(client)
    for _ in range(2):
        post(client, f"{API}/{key}/ready", payload)
    step(client, create(client), "cancel")
    create(client)
    result = ask("Today orders got packed.", {"kind": "sales", "period": "day"})
    assert result["title"] == "Today · Orders packed · 1"
    assert [r["value"] for r in result["chart"]["rows"]] == [2, 1, 0]
    yesterday = ask("And yesterday?", result["context"])
    assert yesterday["title"] == "Yesterday · Orders packed · 0"
    assert ask("And picked up?", yesterday["context"])["title"] == "Yesterday · Picked up · 0"
    assert ask("And picked up?", result["context"])["title"] == "Today · Picked up · 0"
    assert ask("How many orders are ready for pickup?")["title"] == "Ready for pickup · 1"
    assert ask("What’s ready now?")["title"] == "Ready for pickup · 1"
    assert ask("How many orders are open?")["title"] == "Open orders now · 2"
    step(client, key, "complete", pin=pin)
    assert ask("How many orders are ready for pickup?")["title"] == "Ready for pickup · 0"
    pickup = ask("Today's orders delivered.")
    assert "Home deliveries aren’t recorded" in pickup["lines"][0]
    assert pickup["title"] == "Today · Picked up · 1"
    assert [r["value"] for r in pickup["chart"]["rows"]] == [2, 1, 1]
    assert ask("How many were packed in the last 7 days?", pickup["context"])["title"] == (
        "Last 7 days · Orders packed · 1"
    )
    assert ask("How many orders were placed this week?")["title"] == "Last 7 days · Orders received · 3"
    assert ask("ഇന്ന് എത്ര ഓർഡറുകൾ പാക്ക് ചെയ്തു?", inputLang="ml-IN")["title"] == result["title"]
    assert ask("आज कितने ऑर्डर पैक हुए?", lang="hi-IN")["title"] == "आज · पैक किए गए ऑर्डर · 1"
    assert ask("How many orders were packed today?", lang="ml-IN")["title"] == "ഇന്ന് · പാക്ക് ചെയ്ത ഓർഡറുകൾ · 1"


def test_order_reports_preserve_unsupported_filters_and_never_change_orders(client):
    create(client)
    before = board(client)
    for text in (
        "How many orders for Green Basket?",
        "How many butter orders were received?",
        "How many orders did Vijay place today?",
        "How many orders have been returned?",
        "What is the status of my order?",
        "Mark all orders ready",
        "How many orders were packed last year?",
        "How many orders were packed today and yesterday?",
        "How many pending orders yesterday?",
        "What about milk?",
    ):
        result = post(client, "/api/plan", {
            "revision": before["revision"], "text": text,
            "context": {"kind": "order_packed", "period": "day"},
        })
        assert result["kind"] == "clarify" and "token" not in result, (text, result)
    assert board(client) == before


def test_pickup_names_do_not_replace_authenticated_identity(client):
    req = body(client, items=BASKET, pickupName="  പാറു  Jose ")
    accepted = post(client, API, req)
    assert accepted["orders"][0]["customer"] == "പാറു Jose"
    assert accepted["customer"].startswith("Guest ")
    assert board(client, "merchant")["orders"][0]["customer"] == "പാറു Jose"
    for value in ("  ", "name\nbad", "a" * 61):
        post(client, API, body(client, items=BASKET, pickupName=value), 422)


def test_order_activity_preserves_independent_review_and_undo(client):
    c = client
    commit(c, {"type": "sale", "items": [{"item": "eggs", "qty": 1}]})
    review = counter(c, {"type": "undo"})
    key = create(c)
    step(c, key, "accept")
    assert shop(c)["canUndo"]
    post(c, "/api/confirm", {"token": review["token"]})
    assert milk(shop(c))["reserved"] == 2
    assert shop(c)["reports"]["day"]["sales"] == 0
    edit = counter(c, {"type": "product", "item": "eggs", "price": 11})
    step(c, key, "cancel")
    post(c, "/api/confirm", {"token": edit["token"]})
    assert milk(shop(c))["reserved"] == 0
    assert next(p for p in board(c)["products"] if p["id"] == "eggs")["price"] == 11


def test_reservation_prevents_undo_of_same_product(client):
    commit(client, {"type": "product", "item": "milk", "price": 37})
    key = create(client)
    step(client, key, "accept")
    assert not shop(client)["canUndo"]
    assert milk(shop(client))["reserved"] == 2


@pytest.fixture
def test_gateway(client, monkeypatch):
    import hmac
    import json

    token = uuid4().hex
    monkeypatch.setenv("RAZORPAY_TEST_KEY_ID", "rzp_test_providerQA")
    monkeypatch.setenv("RAZORPAY_TEST_KEY_SECRET", uuid4().hex)
    monkeypatch.setenv("RAZORPAY_TEST_WEBHOOK_SECRET", token)
    provider_id = "order_" + uuid4().hex[:12]
    payment_id = "pay_" + uuid4().hex[:12]
    refund_id = "rfnd_" + uuid4().hex[:12]
    payment = dict(
        order_id=provider_id,
        id=payment_id,
        status="captured",
        captured=True,
        amount=9600,
        currency="INR",
    )
    state = {"items": [], "calls": [], "payment": payment, "refund": "processed"}

    def provider(path, body=None, *, headers=None):
        if path == "orders":
            return {"id": provider_id, "amount": 9600, "currency": "INR"}
        if path == f"orders/{provider_id}/payments":
            rows = state["items"]
            return {"count": len(rows), "items": rows}
        if path == f"payments/{payment_id}/refund":
            assert headers["X-Refund-Idempotency"] == body["receipt"]
            assert body["amount"] == 9600
            state["calls"].append(body["receipt"])
            if state["refund"] == "timeout":
                raise checkout.HTTPException(502, "timeout")
        else:
            assert path == f"payments/{payment_id}/refunds/{refund_id}"
        return dict(
            id=refund_id, payment_id=payment_id, status=state["refund"], amount=9600, currency="INR"
        )

    def event(*, signed=True, **values):
        item = {**payment, **values}
        data = {"event": "payment." + item["status"], "payload": {"payment": {"entity": item}}}
        raw = json.dumps(data, indent=1).encode()
        signature = hmac.digest(token.encode(), raw, "sha256").hex()
        return client.post(
            API + "/webhook",
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-Razorpay-Signature": signature if signed else "0" * 64,
            },
        )

    monkeypatch.setattr(checkout, "_request", provider)
    key = create(client)
    step(client, key, "accept")
    step(client, key, "checkout")
    return key, event, state


def test_callback_replay_and_refund_before_packing(client, test_gateway):
    key, event, state = test_gateway
    assert event(signed=False).status_code == 401
    assert event(amount=1).status_code == 409
    assert event(status="failed", captured=False).status_code == 200
    assert board(client)["orders"][0]["attemptFailed"]
    assert event().status_code == 200
    first = board(client)
    assert first["orders"][0]["status"] == "paid"
    assert event().status_code == 200
    assert event(status="failed", captured=False).status_code == 200
    assert board(client) == first
    state["refund"] = "pending"
    pending = step(client, key, "refund")["orders"][0]
    assert pending["refundStatus"] == "pending" and "pin" not in pending
    step(client, key, "pack", 409)
    assert milk(shop(client))["reserved"] == 2
    state["refund"] = "processed"
    final = step(client, key, "refund")
    assert final["orders"][0]["refundStatus"] == "processed"
    assert final["orders"][0]["status"] == "cancelled"
    assert milk(shop(client))["reserved"] == 0
    assert step(client, key, "refund") == final
    assert len(state["calls"]) == 1
    assert event().status_code == 200
    assert board(client) == final


def test_cancel_unpaid_then_late_capture_does_not_duplicate_stock(client, test_gateway):
    key, event, state = test_gateway
    previous = body(client)
    url = f"{API}/{key}/cancel"
    cancelled = post(client, url, previous)
    assert post(client, url, previous) == cancelled
    assert milk(cancelled)["qty"] == 9 and cancelled["orders"][0]["status"] == "cancelled"
    assert event().status_code == 200
    assert event().status_code == 200
    assert board(client)["orders"][0]["refundStatus"] == "processed"
    assert len(state["calls"]) == 1 and milk(shop(client))["reserved"] == 0
    assert shop(client)["reports"]["day"]["sales"] == 0


def test_capture_during_cancel_requires_separate_refund_confirmation(client, test_gateway):
    key, _, state = test_gateway
    state["items"] = [{**state["payment"], "status": "authorized", "captured": False}]
    step(client, key, "cancel", 409)
    assert milk(shop(client))["reserved"] == 2
    state["items"] = [state["payment"]]
    assert step(client, key, "cancel")["orders"][0]["status"] == "paid"
    assert not state["calls"]
    step(client, key, "pack")
    step(client, key, "refund", 409)
    assert not state["calls"]


def test_refund_network_retry_keeps_same_identity(client, test_gateway):
    key, event, state = test_gateway
    assert event().status_code == 200
    state["refund"] = "timeout"
    step(client, key, "refund", 502)
    step(client, key, "pack", 409)
    assert milk(shop(client))["reserved"] == 2
    state["refund"] = "processed"
    step(client, key, "refund")
    assert len(state["calls"]) == 2 and len(set(state["calls"])) == 1
    assert milk(shop(client))["reserved"] == 0


def test_pickup_only_offers_whole_units_without_rounding_up(client):
    commit(client, {"type": "product", "item": "rice", "qty": 1.75})
    rice = next(p for p in board(client)["products"] if p["id"] == "rice")
    assert rice["qty"] == 1
    post(client, API, body(client, items=[{"item": "rice", "qty": 2}]), 409)


@pytest.mark.parametrize("captured", [True, False])
def test_idle_sweep_recovers_expired_checkout_without_browser(client, test_gateway, captured):
    from app.orders import sweep

    _, _, state = test_gateway
    if captured:
        state["items"] = [state["payment"]]
    now = TODAY + timedelta(minutes=16)
    assert sweep.run(main.app.state.db, now)["paid" if captured else "expired"] == 1
    assert not any(sweep.run(main.app.state.db, now).values())
    assert board(client)["orders"][0]["status"] == ("paid" if captured else "expired")
    assert milk(shop(client))["reserved"] == (2 if captured else 0)


def test_lost_test_configuration_cannot_convert_checkout_to_simulation(
    client, test_gateway, monkeypatch
):
    key, event, _ = test_gateway
    monkeypatch.delenv("RAZORPAY_TEST_KEY_ID")
    step(client, key, "pay", 403)
    assert event().status_code == 503
    assert board(client)["orders"][0]["status"] == "accepted"
    assert milk(shop(client))["reserved"] == 2


def test_missing_webhook_secret_and_invalid_replayed_receipt(client, test_gateway, monkeypatch):
    key, event, state = test_gateway
    assert event().status_code == 200
    monkeypatch.delenv("RAZORPAY_TEST_WEBHOOK_SECRET")
    assert event().status_code == 503
    step(
        client,
        key,
        "verify",
        422,
        razorpay_order_id=state["payment"]["order_id"],
        razorpay_payment_id=state["payment"]["id"],
        razorpay_signature="0" * 64,
    )
    assert board(client)["orders"][0]["status"] == "paid"
    assert not state["calls"]


def test_checkout_failure_does_not_release_another_customers_items(client, test_gateway):
    key, event, state = test_gateway
    with TestClient(main.app) as other:
        token = post(client, "/api/invite", {})["token"]
        target = post(other, "/api/join", {"token": token})
        other.headers.update({"X-Tinkili-Shop": target["shopId"]})
        step(other, key, "cancel", 404)
        assert event().status_code == 200
        step(other, key, "refund", 404)
        assert board(other)["orders"] == []
        assert not state["calls"]
    assert milk(shop(client))["reserved"] == 2


def test_expired_reservation_blocks_pickup_and_shop_can_release(client, monkeypatch):
    c = client
    commit(c, {"type": "writeoff", "item": "milk", "qty": 9})
    tomorrow = (TODAY + timedelta(days=1)).date().isoformat()
    commit(c, {"type": "receive", "item": "milk", "qty": 2, "expiry": tomorrow})
    key = create(c, [{"item": "milk", "qty": 2}])
    step(c, key, "accept")
    pin = step(c, key, "pay")["orders"][0]["pin"]
    step(c, key, "pack")
    step(c, key, "ready")
    monkeypatch.setattr(main, "now", lambda: TODAY + timedelta(hours=34))
    before = shop(c)
    blocked = c.post(f"{API}/{key}/complete", json=body(c, pin=pin))
    assert blocked.status_code == 409 and "no longer sellable" in blocked.text
    assert shop(c)["reports"] == before["reports"] and milk(shop(c))["reserved"] == 2
    url = f"{API}/{key}/release"
    request = body(c)
    released = post(c, url, request)
    order = released["orders"][0]
    assert order["status"] == "cancelled" and order["refundStatus"] == "simulated"
    assert post(c, url, request) == released
    assert milk(shop(c))["reserved"] == 0 and milk(shop(c))["expired"] == 2
    assert shop(c)["reports"]["day"]["sales"] == 0
    step(c, key, "complete", 409, pin=pin)


def test_release_refunds_captured_payment_once(client, test_gateway):
    key, event, state = test_gateway
    assert event().status_code == 200
    step(client, key, "pack")
    url = f"{API}/{key}/release"
    state["refund"] = "pending"
    pending = post(client, url, body(client))["orders"][0]
    assert pending["status"] == "packing" and pending["refundStatus"] == "pending"
    step(client, key, "ready", 409)
    state["refund"] = "processed"
    final = post(client, url, body(client))["orders"][0]
    assert final["status"] == "cancelled" and final["refundStatus"] == "processed"
    assert milk(shop(client))["reserved"] == 0
    assert len(state["calls"]) == 1


def test_unstated_payment_method_is_disclosed_before_confirmation(client):
    sale = {"type": "sale", "items": [{"item": "milk", "qty": 1}]}
    assumed = counter(client, sale)
    assert assumed["action"]["method"] == "cash"
    assert main.UNSTATED_METHOD in assumed["lines"]
    stated = counter(client, {**sale, "method": "upi"})
    assert main.UNSTATED_METHOD not in stated["lines"]


def test_released_orders_leave_room_on_a_full_board(client, monkeypatch):
    from app.orders import metrics

    monkeypatch.setattr(metrics, "BOARD_LIMIT", 2)
    c = client
    for _ in range(2):
        key = create(c, [{"item": "milk", "qty": 1}])
        step(c, key, "accept")
        step(c, key, "pay")
        post(c, f"{API}/{key}/release", body(c))
    assert create(c, [{"item": "milk", "qty": 1}])


def test_failed_refund_is_retried_as_a_new_attempt(client, test_gateway):
    key, event, state = test_gateway
    assert event().status_code == 200
    state["refund"] = "failed"
    assert step(client, key, "refund")["orders"][0]["refundStatus"] == "failed"
    state["refund"] = "processed"
    final = step(client, key, "refund")["orders"][0]
    assert final["refundStatus"] == "processed" and final["status"] == "cancelled"
    assert len(state["calls"]) == 2 and len(set(state["calls"])) == 2
    assert milk(shop(client))["reserved"] == 0


def test_second_capture_on_a_paid_order_is_refunded_once(client, test_gateway, monkeypatch):
    key, event, state = test_gateway
    assert event().status_code == 200
    first = state["payment"]["id"]
    second = "pay_" + uuid4().hex[:12]
    refunded = []

    def provider(path, body=None, *, headers=None):
        assert path == f"payments/{second}/refund" and body["amount"] == 9600
        refunded.append(headers["X-Refund-Idempotency"])
        return dict(id="rfnd_second1", payment_id=second, status="processed", amount=9600, currency="INR")

    monkeypatch.setattr(checkout, "_request", provider)
    assert event(id=second).status_code == 200
    assert event(id=second).status_code == 200
    order = board(client)["orders"][0]
    assert order["status"] == "paid" and order["paymentId"] == first
    assert order["extraRefunds"] == ["processed"] and "refundStatus" not in order
    assert len(refunded) == 1 and milk(shop(client))["reserved"] == 2
