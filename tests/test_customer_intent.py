"""Exercise shopper lists through the public API with no remote budget."""

import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant.lexicon import LABELS


@pytest.fixture
def shopper(tmp_path, monkeypatch):
    for key in ("K_SERVICE", "RAZORPAY_TEST_KEY_ID", "RAZORPAY_TEST_KEY_SECRET"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "customer.sqlite"))
    monkeypatch.setenv("SARVAM_API_KEY", "no-remote-budget")
    monkeypatch.setattr(main.store, "UID_CALLS", 0)
    with TestClient(main.app) as client:
        yield client


@pytest.mark.parametrize("endpoint, extra", [("basket", {"revision": 0}), ("stores/list", {})])
def test_questions_merchant_actions_and_unsafe_changes_never_reach_basket_or_ai(shopper, endpoint, extra):
    before = shopper.get("/api/stores").raise_for_status().json()
    for text in (
        "Sold 2 milk",
        "I gave 2 milk",
        "bill 2 milk",
        "Do you stock 2 milk",
        "How much for 2 milk?",
        "Do not add 2 milk",
        "Don’t buy 2 milk",
        "No milk, only 2 bread",
        "2 milk or 1 bread",
        "2 milk instead of 3 eggs",
        "Remove 2 milk from my cart",
        "change 2 milk to 1",
        "I ordered 2 milk",
        "Where is my order 23?",
        "2 milk on 26/12",
        "Milk B2",
        "Coconut oil 500ml",
        "പാൽ",
        "दूध",
        "2 milk tomorrow",
        "Check out and pay for 2 milk",
        "2 milk + ₹20",
        "add 2 milk to stock",
        "1 milk from Green Basket",
        "Order 2 bread at Nila Bakery",
        "2 milk at Daily Mart",
        "2 दूध नहीं चाहिए",
        "2 दूध का दाम",
        "രണ്ട് പാൽ വേണ്ട",
        "രണ്ട് പാൽ ഉണ്ടോ",
        "മൂന്ന് പാലിന്റെ വില എത്ര",
        "2 பால் கிடைக்குமா",
        "2 ಹಾಲು ಬೇಡ",
    ):
        response = shopper.post("/api/" + endpoint, json=dict(lang="en-IN", text=text, **extra))
        assert response.status_code == 422, (text, endpoint, response.text)
    assert shopper.get("/api/stores").json() == before
    assert shopper.get("/api/orders").json()["orders"] == []


@pytest.mark.parametrize("lang,labels", LABELS.items(), ids=LABELS.keys())
def test_all_display_languages_support_a_quantity_and_product_locally(shopper, lang, labels):
    data = {"revision": 0, "lang": lang + "-IN", "text": "2 " + labels[0]}
    response = shopper.post("/api/basket", json=data)
    assert response.json() == {"items": [{"item": "milk", "qty": 2}]}


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Could I have two packets of milk?", {"milk": 2}),
        ("Can you please add 2 milk to my cart please?", {"milk": 2}),
        ("Add a loaf of bread", {"bread": 1}),
        ("Order two packets of milk", {"milk": 2}),
        ("Can I order 2 milk with 1 bread?", {"milk": 2, "bread": 1}),
        ("2 milk plus 1 bread", {"milk": 2, "bread": 1}),
        ("എനിക്ക് രണ്ട് കിലോ അരി വേണം", {"rice": 2}),
        ("मुझे २ किलो चावल चाहिए", {"rice": 2}),
        ("मुझे दूध 2 पैकेट दे दो", {"milk": 2}),
        ("mujhe do doodh aur ek bread de do", {"milk": 2, "bread": 1}),
    ],
)
def test_customer_requests_produce_a_quote_without_placing_an_order(shopper, text, expected):
    action = {"revision": 0, "lang": "en-IN", "text": text}
    basket = shopper.post("/api/basket", json=action).raise_for_status().json()
    assert {item["item"]: item["qty"] for item in basket["items"]} == expected
    quote = shopper.post("/api/orders/quote", json={"revision": 0, **basket})
    assert quote.status_code == 200
    board = shopper.get("/api/orders").json()
    assert board["revision"] == 0 and board["orders"] == []
