"""Counter transcripts run through the same planner as the microphone and the keyboard."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant import language, sarvam
from app.shop.domain import IST

DAY = datetime(2026, 12, 27, 10, 0, tzinfo=IST)
BILL = {"type": "sale", "items": [{"item": "bread", "qty": 1}], "method": "cash"}
HINDI = "आशा ने 2 मिल्क पैकेट्स और 1 ब्रेड लिया। 60 रुपये यूपीआई से दिए, बाकी उधार लिख दो।"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "turns.sqlite"))
    # This fixture exercises the local parser or its legacy provider contract.
    monkeypatch.setenv("TINKILI_INTERPRETER", "offline")
    monkeypatch.setenv("SARVAM_API_KEY", "no-network")
    monkeypatch.setattr(main, "now", lambda: DAY)
    monkeypatch.setattr(language, "_today", DAY.date)
    monkeypatch.setattr(
        sarvam.httpx, "post", lambda *a, **k: pytest.fail("Unexpected provider call")
    )
    with TestClient(main.app) as client:
        yield client


def shop(client):
    return client.get("/api/shop").raise_for_status().json()


def ask(client, text, **kw):
    return (
        client.post("/api/plan", json={"text": text, "revision": 0, **kw}).raise_for_status().json()
    )


def confirm(client, plan, status=200):
    r = client.post("/api/confirm", json={"token": plan["token"]})
    assert r.status_code == status, r.text
    return r.json()


def product(state, name="milk"):
    return next(x for x in state["products"] if x["id"] == name)


@pytest.mark.parametrize(
    "text",
    [
        "So milk packet pack B2 has 5 more stock has came today. Can you add it to the stock?",
        "Add 5 milk to stock",
        "Can you add 5 milk packets to stock?",
        "Please add 5 milk to my inventory.",
        "Received 5 milk packets",
        "Received 5 blue milk",
        "Received 5 milk at B2",
        "Received five Milma 500 ml",
        "5 more packets of milk arrived today",
        "I got 5 more milk packets",
        "I have received 5 milk",
        "5 packets of milk have arrived",
        "പാൽ അഞ്ച് പാക്കറ്റ് കൂടി വന്നു. സ്റ്റോക്കിൽ ചേർക്കാമോ?",
        "दूध के पाँच पैकेट और आए हैं, स्टॉक में जोड़ दो।",
        "Doodh ke 5 packet aaye hain, stock mein jod do",
        "അഞ്ച് പാക്കറ്റ് പാൽ സ്റ്റോക്കിൽ ചേർക്കൂ",
        "पाँच पैकेट दूध स्टॉक में जोड़ दो",
    ],
)
def test_receipt_inside_bill_is_independent_and_idempotent(client, text):
    before = shop(client)
    p = ask(client, text, draft=BILL, context={"kind": "sales", "period": "day"})
    assert p["kind"] == "review" and p["receipt"] != p["token"]
    assert p["action"] == {"type": "receive", "item": "milk", "qty": 5}
    assert "9 → 14" in p["lines"][0] and "Payment not recorded" in p["lines"][1]
    assert shop(client) == before
    confirm(client, {"token": p["receipt"]}, 409)
    saved = confirm(client, p)
    assert saved == confirm(client, p)
    assert product(saved)["qty"] == 14
    assert saved["accounts"] == before["accounts"]
    assert saved["reports"] == before["reports"]
    assert product(saved, "bread") == product(before, "bread")


@pytest.mark.parametrize(
    "text",
    [
        "Received 5 milk from shelf B1",
        "Received 5 milk at B1",
        "Received 5 milk 1L",
        "Received 5 milk and 2 bread",
        "Received 5 milk, 2 damaged",
        "Received 2 milk for ₹100",
        "Don't add five milk packets",
        "Did five more packets of milk come in today?",
        "If another five milk packets arrive tomorrow, how many will I have?",
        "Received 0 milk",
        "Received -5 milk",
        "Received 2.5 milk",
        "Received 5 or 10 milk",
        "Received 2 crates of milk",
        "Received 2 meat",
        "Received 5 milk from Ravi paid ₹500",
        "Add 5 milk",
        "I need 5 milk packets",
        "Received 5 milk at ₹25 each and ₹28 each",
        "Add 5 milk to their shopping list",
        "Add 5 milk to other shop stock",
        "Cancel",
        "Yes",
        "Paid",
        "Do not add a new item called Curd",
        "Delete all shop records",
        "Received 5 milk from Ravi last week, paid 50",
        "Received 5 milk at ₹25 per kg",
        "Received 5 milk at ₹25 per box",
        "Received 5 milk from Ravi from Suresh paid 10",
        "Received 5 milk from Ravi paid 0 paid in full",
        "I delivered 5 milk",
        "Received 5 milk?",
        "Add 2 milk to shopping",
        "2 milk to buy",
        "5 milk for free",
        "2 milk for the shop",
        "I need 5 milk in stock",
    ],
)
def test_never_guess_a_write(client, text):
    before = shop(client)
    result = ask(client, text)
    assert result["kind"] == "clarify" and "token" not in result, result
    assert shop(client) == before


def test_correct_cancel_supersede_and_expire(client, monkeypatch):
    guide = ask(client, "Milk arrived")
    assert guide["kind"] == "guide" and "token" not in guide
    initial = ask(client, "5 packets", receipt=guide["receipt"])
    bad = ask(client, "Actually it was 15 packets, not 3", receipt=initial["receipt"])
    assert bad["kind"] == "clarify" and "token" not in bad
    changed = ask(client, "Actually it was 15 packets, not 5", receipt=initial["receipt"])
    assert changed["action"]["qty"] == 15 and "9 → 24" in changed["lines"][0]
    assert "₹375" in changed["lines"][1]
    confirm(client, initial, 409)
    cancelled = ask(client, "Cancel", receipt=changed["receipt"])
    assert cancelled["cancelled"] and "receipt" not in cancelled
    confirm(client, changed, 409)
    data = {"revision": 0, "text": "7 packets", "receipt": guide["receipt"]}
    assert client.post("/api/plan", json=data).status_code == 409
    data["receipt"] = ask(client, "Milk arrived")["receipt"]
    when = main.time.time()
    monkeypatch.setattr(main.time, "time", lambda: when + 610)
    assert client.post("/api/plan", json=data).status_code == 409
    assert shop(client)["revision"] == 0


def test_receipt_bound_to_shop_and_revision(client):
    p = ask(client, "Received five milk")
    cookies = dict(client.cookies)
    payload = {"revision": 0, "text": "Change it to 6", "receipt": p["receipt"]}
    client.cookies.clear()
    assert client.post("/api/plan", json=payload).status_code == 409
    confirm(client, p, 409)
    client.cookies.clear()
    client.cookies.update(cookies)
    assert client.post("/api/plan", json={**payload, "guide": {}}).status_code == 422
    confirm(client, ask(client, "Bill 1 milk"))
    assert client.post("/api/plan", json=payload).status_code == 409
    assert product(shop(client))["qty"] == 8


def test_late_cancel_cannot_remove_the_next_review(client):
    earlier = ask(client, "Received 5 milk")
    current = ask(client, "1 bread")
    for _ in range(2):
        assert client.post("/api/discard", json={"token": earlier["receipt"]}).status_code == 200
    assert confirm(client, current)["revision"] == 1
    pending = ask(client, "2 milk", revision=1)
    client.post("/api/discard", json={"token": pending["token"]}).raise_for_status()
    confirm(client, pending, 409)


@pytest.mark.parametrize("words", ["Make that 3 milk", "3 milk", "3 milk packets", "3 packets"])
def test_corrections_never_append_to_bill_or_reopen_supplier_debt(client, words):
    receipt = ask(client, "Received 5 milk from Ravi today, paid in full", draft=BILL)
    assert receipt["action"]["supplier"] == "ravi"
    updated = ask(client, words, receipt=receipt["receipt"], draft=BILL)
    assert updated["action"] == dict(type="receive", item="milk", qty=3, supplier="ravi", paid=75)
    rejected = ask(client, "Remove the milk", receipt=updated["receipt"], draft=BILL)
    assert rejected["kind"] == "clarify" and not rejected.get("token")
    assert ask(client, "Don’t save", receipt=updated["receipt"])["cancelled"]
    confirm(client, updated, 409)


def test_undo_sale_cannot_reverse_stock_action(client):
    confirm(client, ask(client, "Received 5 milk"))
    assert ask(client, "Undo the last sale", revision=1)["kind"] == "clarify"
    confirm(client, ask(client, "Sold one milk", revision=1))
    undo = ask(client, "Undo the last sale", revision=2)
    assert undo["action"]["type"] == "undo"
    assert product(confirm(client, undo))["qty"] == 14


@pytest.mark.parametrize(
    "request_text,hint",
    [
        ("The latest purchase cost is ₹26 per packet.", "cost per unit"),
        ("Close Asha's pending credit request", "pending request"),
        ("Collect ₹200 from someone who owes ₹140", "who paid"),
        ("Remind Asha tomorrow about the outstanding ₹140", "due dates"),
        ("Received 5 milk, 2 damaged", "sellable"),
    ],
)
def test_unsupported_actions_do_not_show_an_unrelated_report(client, request_text, hint):
    p = ask(client, request_text)
    assert p["kind"] == "clarify" and hint in p["lines"][0]
    assert "token" not in p and shop(client)["revision"] == 0


def test_local_script_and_latin_name_return_the_same_balance(client):
    assert (
        ask(client, "आशा का उधार कितना है?")["lines"]
        == ask(client, "How much does Asha owe?")["lines"]
    )


@pytest.mark.parametrize("payment,paid", [("unpaid", 0), ("Paid ₹50", 50), ("Paid in full", 125)])
def test_named_supplier_requires_explicit_terms(client, payment, paid):
    step = ask(client, "Received 5 milk from Ravi at ₹25 each, expiry 2027-01-01")
    assert step["kind"] == "guide" and "token" not in step
    updated = ask(client, payment, receipt=step["receipt"])
    assert updated["action"] == dict(
        type="receive", item="milk", qty=5, cost=25, supplier="ravi", expiry="2027-01-01", paid=paid
    )
    saved = confirm(client, updated)
    assert next(a["balance"] for a in saved["accounts"] if a["id"] == "ravi") == 575 - paid
    assert product(saved)["qty"] == 14


def test_explicit_unpaid_never_becomes_paid_by_default(client):
    first = ask(client, "Today I received 5 milk packets. I paid nothing yet.")
    assert first["kind"] == "guide" and "supplier" in first["lines"][0]
    result = ask(client, "From Ravi", receipt=first["receipt"])
    assert result["action"]["paid"] == 0 and result["action"]["supplier"] == "ravi"
    other = ask(client, "Received 10 milk at ₹25 each from Ravi. Paid ₹100. Rest due Friday.")
    assert other["action"]["due"] == "2027-01-01" and other["action"]["paid"] == 100
    assert "₹450 → ₹600" in other["lines"][-1]
    assert shop(client)["revision"] == 0


@pytest.mark.parametrize(
    "text,action,fields",
    [
        ("Set stock of milk to 5", "product", {"qty": 5}),
        ("I counted 5 milk", "product", {"qty": 5}),
        ("Add 5 milk to the buy list", "buy", {"qty": 5}),
        ("Remove milk from my buy list", "buy", {"qty": 0}),
        ("Set milk price to ₹30", "product", {"price": 30}),
        ("Can you sell 2 milk?", "sale", {"items": [{"item": "milk", "qty": 2}]}),
        (
            "Add Curd 500 g, 10 tubs, sell at ₹42, cost ₹34.",
            "product",
            {"qty": 10, "cost": 34, "name": "Curd 500 g", "unit": "tub", "price": 42},
        ),
    ],
)
def test_different_operations_with_overlapping_product_words(client, text, action, fields):
    p = ask(client, text)
    assert p["kind"] == "review" and p["action"]["type"] == action, p
    assert fields.items() <= p["action"].items()
    assert "customer" not in p["action"]
    assert shop(client)["revision"] == 0


def test_saaras_hindi_split_bill_uses_only_explicit_numbers(client):
    p = ask(client, HINDI, inputLang="hi-IN")
    assert p["action"] == dict(
        type="sale",
        customer="asha",
        paid=60,
        method="upi",
        items=[dict(item="milk", qty=2), dict(item="bread", qty=1)],
    )
    assert p["title"] == "Sale · ₹96"
    saved = confirm(client, p)
    assert saved["reports"]["day"]["credit"] == 36 and saved["reports"]["day"]["upi"] == 60
    assert next(a["balance"] for a in saved["accounts"] if a["id"] == "asha") == 176
    assert len(saved["accounts"]) == 2


@pytest.mark.parametrize("lang,name", [("ml-IN", "പാൽ"), ("hi-IN", "दूध")])
def test_receipt_display_and_voice_use_their_own_language_without_translation(client, lang, name):
    prompt = ask(client, "Milk arrived", lang=lang)
    assert name in prompt["lines"][0] and prompt["speech"]["lang"] == lang
    p = ask(client, "Five packets", receipt=prompt["receipt"], replyLang=lang)
    assert p["title"] == "Receive 5 × Milk"
    assert name in p["speech"]["text"] and p["speech"]["lang"] == lang
    changed = ask(client, "From Ravi", receipt=p["receipt"], lang=lang)
    result = ask(client, "paid 50", receipt=changed["receipt"], lang=lang)
    assert name in result["title"]
    assert "₹450 → ₹525" in result["lines"][-1]
    assert "Ravi" not in result["speech"]["text"] and "₹" not in result["speech"]["text"]


@pytest.mark.parametrize("pending", [False, True])
@pytest.mark.parametrize(
    ("text", "item"),
    [
        ("A new stock has came, so you just list me the current stock.", None),
        ("A new stock has came, so you just list me the current stock?", None),
        ("We received new stock, please list the current stock.", None),
        ("I got new stock, list all items.", None),
        ("I received 5 milk. Could you show me the current stock?", None),
        ("We received 5 packets of milk. Can you list the current stock for bread?", "bread"),
        ("A fresh delivery arrived. How much milk do we have now?", "milk"),
        ("We received 5 milk, tell me how much bread is left?", "bread"),
        ("Current stock", None),
    ],
)
def test_inventory_report_after_delivery_description(client, text, item, pending):
    before = shop(client)
    receipt = ask(client, "Received 5 milk")["receipt"] if pending else None
    report = ask(client, text, draft=BILL, receipt=receipt)
    assert report["kind"] == "answer" and report["route"] == "local"
    assert "token" not in report and "action" not in report
    assert report["context"]["kind"] == "stock" and report["context"].get("item") == item
    lines = report["lines"]
    assert len(lines) == (1 if item else len(before["products"]))
    if item != "bread":
        assert any("Milk · 9 available" in line for line in lines)
    if item != "milk":
        assert any("Bread · 6 available" in line for line in lines)
    assert shop(client) == before
    if receipt:
        correction = ask(client, "7 milk", receipt=receipt, context=report["context"], draft=BILL)
        assert correction["action"] == {"type": "receive", "qty": 7, "item": "milk"}
        assert "9 → 16" in correction["lines"][0]


@pytest.mark.parametrize(
    "text",
    [
        "Did we receive 5 milk packets? Show the current stock.",
        "We received milk. Can you show the stock of oat milk?",
        "We received milk. Please list the stock of salt.",
        "If we received milk, show me the current stock.",
        "We received 5 milk, paid ₹100. Please list stock.",
        "We received 5 milk, add it to stock and show current stock.",
    ],
)
def test_inventory_request_does_not_guess_or_silently_apply_changes(client, text):
    before = shop(client)
    plan = ask(client, text)
    assert plan["kind"] == "clarify" and "token" not in plan
    assert shop(client) == before


@pytest.mark.parametrize(
    "text",
    [
        "Cancel the delivery",
        "Cancel this delivery.",
        "Please discard the receipt",
        "Don’t add this",
        "Do not save it",
        "Please don't add it to stock",
        "No, thanks",
    ],
)
def test_explicit_delivery_cancellation_revokes_pending_confirmation(client, text):
    first = ask(client, "Received 5 milk")
    result = ask(client, text, receipt=first["receipt"])
    assert result.get("cancelled") and "token" not in result
    confirm(client, first, 409)
    assert shop(client)["revision"] == 0


@pytest.mark.parametrize(
    "text", ["Cancel the delivery?", "How much milk is left if I cancel this delivery?"]
)
def test_cancellation_questions_do_not_discard_receipts(client, text):
    first = ask(client, "Received 5 milk")
    result = ask(client, text, receipt=first["receipt"])
    assert not result.get("cancelled") and "token" not in result
    corrected = ask(client, "Actually 7 packets", receipt=first["receipt"])
    assert corrected["action"]["qty"] == 7
