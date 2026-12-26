from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.assistant import product_guide
from app.assistant.product_guide import Guide, turn
from app.shop import domain, transactions

DAY = "2026-12-26"
OPEN = "A new item came into my shop, can you help me add it?"
PRODUCTS = domain.view(domain.start(True, DAY), DAY)["products"]


def follow(text, guide=None, lang="en"):
    previous = Guide.model_validate(guide) if guide is not None else None
    return turn(text, previous, PRODUCTS, lang)


@pytest.mark.parametrize(
    "phrase",
    [
        OPEN,
        "Can you help me add an item?",
        "Add a new product",
        "New item",
        "I have a new product",
        "Mere shop mein naya item aaya hai, add karna hai",
        "मेरी दुकान में एक नया सामान आया है, इसे जोड़ने में मदद करो",
        "എന്റെ കടയിൽ ഒരു പുതിയ സാധനം വന്നു. അത് ചേർക്കാൻ സഹായിക്കുമോ?",
        "പുതിയൊരു ഐറ്റം ആഡ് ചെയ്യണം",
        "ഒരു പുതിയ item add ചെയ്യണം",
    ],
)
def test_start_asks_for_just_the_name(phrase):
    result = follow(phrase)
    assert result["kind"] == "guide" and result["guide"] == {}
    assert result["field"] == "name" and len(result["lines"]) == 1
    assert "token" not in result and "action" not in result


def test_incremental_state_becomes_an_ordinary_reviewable_action():
    state = domain.start(True, DAY)
    before = deepcopy(state)
    reply = follow(OPEN)
    for value, field in [
        ("It's called Curd 500 ml", "price"),
        ("42 rupees", "qty"),
        ("10", "unit"),
    ]:
        reply = follow(value, reply["guide"])
        assert reply["field"] == field and len(reply["lines"]) == 1
    result = follow("a packet", reply["guide"])
    assert result == dict(type="product", name="Curd 500 ml", price=42, qty=10, unit="packet")
    assert state == before and "token" not in result
    title, rows = transactions.execute(deepcopy(state), result, DAY, True)
    assert title == "Add Curd 500 ml" and "₹42 per packet" in rows[0]
    assert state == before


@pytest.mark.parametrize(
    "lang,name,price,count,expected",
    [
        ("ml-IN", "സോപ്പ്", "മുപ്പത് രൂപ", "12 പാക്കറ്റ്", (30, 12, "packet")),
        ("ml", "സോപ്പ്", "വിൽപ്പന വില 30 രൂപ", "പന്ത്രണ്ട് പാക്കറ്റ്", (30, 12, "packet")),
        ("hi", "साबुन", "५० रुपये", "७ पैकेट", (50, 7, "packet")),
        ("hi-IN", "साबुन", "दाम पचास रुपए", "बारह बोतल", (50, 12, "bottle")),
        ("en", "Peanut Oil", "one hundred and fifty", "four bottles", (150, 4, "bottle")),
        ("en", "ഫ്രൂട്ട് ജ്യൂസ്", "₹28.50", "എട്ട് bottles", (28.5, 8, "bottle")),
        ("hinglish", "Sun Soap", "daam 15 rupees", "chaar pieces", (15, 4, "piece")),
    ],
)
def test_mixed_speech_and_local_prompts(lang, name, price, count, expected):
    reply = follow(OPEN, lang=lang)
    for text in (name, price, count):
        if lang != "en":
            assert reply["original"].startswith("Add a new item\n")
        reply = follow(text, reply["guide"], lang)
    assert (reply["price"], reply["qty"], reply["unit"]) == expected
    assert reply["type"] == "product" and reply["name"] == name


@pytest.mark.parametrize(
    "details,expected",
    [
        ("₹32 per packet, 10 packets", dict(price=32, qty=10, unit="packet")),
        ("50 rupees and 10 packets", dict(price=50, qty=10, unit="packet")),
        ("price 12.50 cost 10 stock 8 boxes", dict(price=12.5, cost=10, qty=8, unit="box")),
        ("12 bottles at ₹60", dict(price=60, qty=12, unit="bottle")),
        ("cost ₹20, selling price ₹25, 5 packets", dict(cost=20, price=25, qty=5, unit="packet")),
        ("price 40, stock 0 pieces", dict(price=40, qty=0, unit="piece")),
    ],
)
def test_combined_details_avoid_unnecessary_prompts(details, expected):
    assert follow(details, {"name": "Fruit juice"}) == dict(
        type="product", name="Fruit juice", **expected
    )


def test_full_details_in_one_turn_and_optional_expiry():
    result = follow(
        "Add a new product called Sun Soap, selling price 45 per bar, quantity 5, purchase cost 35, expiry 2027-03-31"
    )
    assert result == dict(
        type="product", name="Sun Soap", price=45, unit="bar", qty=5, cost=35, expiry="2027-03-31"
    )
    title, lines = transactions.execute(domain.start(False, DAY), result, DAY, False)
    assert title == "Add Sun Soap" and "Expiry · 2027-03-31" in lines
    with pytest.raises(domain.RuleError):
        transactions.execute(
            domain.start(False, DAY), {**result, "expiry": "2026-01-01"}, DAY, False
        )


@pytest.mark.parametrize("text", ["milk", "Blue Milk", "Doodh", "പാൽ", "Milk 500ml"])
def test_existing_product_or_alias_does_not_create_a_duplicate(text):
    response = follow(text, {})
    assert response["field"] == "name" and "already" in response["lines"][0]
    assert response["guide"] == {}


@pytest.mark.parametrize("text", [
    "cancel", "Cancel it", "വേണ്ട", "റദ്ദാക്കൂ", "रद्द करो", "never mind",
    "Stop listening", "Stop, please", "End the conversation", "Stop now", "മതി മതി", "നിർത്താം", "बस करो",
])
def test_cancel_clears_draft(text):
    reply = follow(text, {"name": "Fruit juice", "price": 45})
    assert reply["kind"] == "answer" and "guide" not in reply and "token" not in reply


@pytest.mark.parametrize(
    "text",
    [
        "Today's sales",
        "What’s in stock?",
        "आज कितनी बिक्री हुई?",
        "ഇന്ന് എത്ര പാൽ വിറ്റു?",
        "What new items should we add?",
        "Show me this week's profit",
    ],
)
def test_other_questions_return_to_normal_router(text):
    assert follow(text) is None and follow(text, {}) is None


@pytest.mark.parametrize(
    "text",
    [
        "2 milk",
        "new sale",
        "Add 2 milk",
        "Change milk price to 12",
        "Receive 4 bread",
        "Asha paid ₹14",
    ],
)
def test_does_not_capture_ordinary_commands(text):
    assert follow(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "0",
        "-20",
        ".50",
        "25.123",
        "30 or 50",
        "20 and 30",
        "20, 30",
        "price 25, price 50",
        "cost -2",
        "expiry 2027-02-31",
        "yes",
    ],
)
def test_invalid_or_conflicting_price_preserves_prior_state(text):
    previous = {"name": "Peanut butter"}
    result = follow(text, previous)
    assert result["guide"] == previous and result["field"] == "price"


@pytest.mark.parametrize(
    "text", ["-1", "1.5 packets", "2 or 3", "more than 10", "two boxes and three packets"]
)
def test_ambiguous_or_fractional_stock_is_not_a_review(text):
    previous = {"name": "Soap", "price": 20}
    result = follow(text, previous)
    assert result["guide"] == previous and result["field"] == "qty"


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "sale"},
        {"token": "a" * 30},
        {"item": "milk"},
        {"qty": True},
        {"qty": -3},
        {"qty": 2.5},
        {"qty": "3"},
        {"price": True},
        {"price": 0},
        {"price": 0.001},
        {"price": "20"},
        {"name": "  "},
        {"unit": "x" * 25},
        {"cost": -5},
        {"expiry": "2027-02-31"},
    ],
)
def test_only_strict_product_fields_in_client_state(bad):
    with pytest.raises(ValidationError):
        product_guide.Guide.model_validate(bad)


def test_guided_http_flow_only_changes_catalogue_after_confirmation(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "guided.sqlite3"))
    with TestClient(main.app) as client:
        original = client.get("/api/shop").json()

        def ask(text, state=None):
            response = client.post("/api/plan", json={"revision": 0, "text": text, "guide": state})
            assert response.status_code == 200, response.text
            return response.json()

        step = ask(OPEN)
        assert step["field"] == "name" and "token" not in step
        step = ask("Orange squash 500 ml", step["guide"])
        assert step["field"] == "price"
        assert ask("What sold today?", step["guide"])["kind"] == "answer"
        assert ask("Cancel", step["guide"])["kind"] == "answer"
        step = ask("₹42 per bottle, cost 35", step["guide"])
        assert step["field"] == "qty"
        review = ask("10 bottles", step["guide"])
        assert review["kind"] == "review" and review["action"]["type"] == "product"
        assert client.get("/api/shop").json() == original
        payload = {"token": review["token"]}
        saved = client.post("/api/confirm", json=payload).json()
        assert saved["revision"] == 1 and len(saved["products"]) == len(original["products"]) + 1
        item = next(p for p in saved["products"] if p["name"] == "Orange squash 500 ml")
        assert (item["price"], item["qty"], item["cost"], item["unit"]) == (42, 10, 35, "bottle")
        assert client.post("/api/confirm", json=payload).json() == saved
        stale = client.post(
            "/api/plan", json={"revision": 0, "text": "10 bottles", "guide": step["guide"]}
        )
        assert stale.status_code == 409
        invalid = client.post(
            "/api/plan", json={"revision": 1, "text": "10", "guide": {"item": "milk"}}
        )
        assert invalid.status_code == 422
