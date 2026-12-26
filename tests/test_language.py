import io
import json
import struct
import wave
from datetime import date

import httpx
import pytest

from app.assistant import language, sarvam
from app.shop import domain


@pytest.fixture
def shop():
    return domain.view(domain.start(True, "2026-12-25"), "2026-12-25")


@pytest.fixture
def parse(shop):
    def local(text):
        return language.interpret(
            text,
            "en-IN",
            shop["products"],
            shop["accounts"],
            "test-only",
            lambda _: pytest.fail(f"Unexpected external call for {text}"),
        )

    return local


ORDER = [{"item": "milk", "qty": 2}, {"item": "bread", "qty": 1}]


@pytest.mark.parametrize(
    "text",
    [
        "2 milk, 1 bread",
        "2x milk, and 1 loaf of bread",
        "two packets of blue milk and one white bread",
        "2 milk 1 bread",
        "२ doodh aur ek bread",
        "दो दूध और एक ब्रेड",
        "2 Milma 500 ml & 1 bread",
    ],
)
def test_simple_bills_are_local(parse, text):
    assert parse(text) == {"type": "sale", "items": ORDER}


@pytest.mark.parametrize(
    "text",
    [
        "Asha took 2 milk and 1 bread, ₹60 by UPI rest on credit.",
        "Asha took 2 milk and 1 bread. ₹60 by UPI, rest on credit.",
        "Asha ne 2 doodh aur ek bread liya, ६० upi baaki udhaar",
        "Asha ne 2 milk packets aur ek bread liya, 60 rupaye UPI se diye, baaki udhaar likh do.",
        "Asha ne do milk packets aur ek bread liya. Sixty rupees UPI se diye, baki udhar mein daal do.",
    ],
)
def test_split_bill(parse, text):
    assert parse(text) == {"type": "sale", "items": ORDER, "customer": "asha", "method": "upi", "paid": 60}


def test_hinglish_cash_split(parse):
    sale = parse("Asha ko 2 bread diye, 30 cash mein diya, baaki udhar likh do")
    assert sale == {
        "type": "sale", "items": [{"item": "bread", "qty": 2}],
        "customer": "asha", "method": "cash", "paid": 30,
    }


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Make that 3 milk", {"type": "change", "items": [{"item": "milk", "qty": 3}]}),
        ("Make the milk three", {"type": "change", "items": [{"item": "milk", "qty": 3}]}),
        ("Remove the milk", {"type": "change", "items": [{"item": "milk", "qty": 0}]}),
        ("Sold three 500 ml packets of Milma milk.", {"type": "sale", "items": [{"item": "milk", "qty": 3}]}),
        ("3, sorry, 2 milk", {"type": "sale", "items": [{"item": "milk", "qty": 2}]}),
        ("2 kg rice", {"type": "sale", "items": [{"item": "rice", "qty": 2}]}),
        ("I need 1 L coconut oil", {"type": "request", "name": "Coconut oil 1L", "qty": 1}),
        (
            "Someone asked for one-litre coconut oil. We don't keep it.",
            {"type": "request", "name": "Coconut oil 1L", "qty": 1},
        ),
        (
            "Received 12 milk from Ravi at ₹25 each, expiry 2027-01-01",
            {
                "type": "receive",
                "item": "milk",
                "qty": 12,
                "supplier": "ravi",
                "cost": 25,
                "expiry": "2027-01-01",
            },
        ),
        ("Set stock of eggs to 11", {"type": "product", "item": "eggs", "qty": 11}),
        ("Set milk price to ₹30.50", {"type": "product", "item": "milk", "price": 30.5}),
        ("watch milk", {"type": "watch", "item": "milk", "enabled": True}),
        ("Buy 10 eggs", {"type": "buy", "item": "eggs", "qty": 10}),
        ("Asha paid ₹60", {"type": "payment", "customer": "asha", "amount": 60}),
        (
            "Asha ji paid Rs. 60.50 by UPI",
            {"type": "payment", "customer": "asha", "amount": 60.5, "method": "upi"},
        ),
        ("Asha ne ६० UPI se diye", {"type": "payment", "customer": "asha", "amount": 60, "method": "upi"}),
        ("I paid ₹100 to Ravi", {"type": "payment", "supplier": "ravi", "amount": 100}),
        ("Asha asked for ₹140 credit", {"type": "credit_request", "customer": "asha", "amount": 140}),
        ("Asha will pay tomorrow", {"type": "promise", "customer": "asha", "due": "2026-12-26"}),
        ("Asha promised to pay on 2 January", {"type": "promise", "customer": "asha", "due": "2027-01-02"}),
    ],
)
def test_counter_intents(parse, monkeypatch, text, expected):
    monkeypatch.setattr(language, "_today", lambda: date(2026, 12, 25))
    assert parse(text) == expected


@pytest.mark.parametrize(
    "text, fields",
    [
        ("milk price", {"topic": "price", "item": "milk"}),
        ("what should I buy tomorrow?", {"topic": "restock", "horizon": 1}),
        ("what expires this week?", {"topic": "expiry", "period": "week"}),
        ("what did people ask for?", {"topic": "requests"}),
        ("show my profit this week", {"topic": "profit", "period": "week"}),
        ("Who still owes me?", {"topic": "credit", "scope": "customer"}),
        ("How much do I owe Ravi?", {"topic": "credit", "supplier": "ravi"}),
        ("How much does Asha owe?", {"topic": "credit", "customer": "asha"}),
        ("How much milk is left?", {"topic": "stock", "item": "milk"}),
        ("What sold the most?", {"topic": "top"}),
        ("What isn’t moving?", {"topic": "slow"}),
        ("Sales this month", {"topic": "revenue", "period": "month"}),
        ("What made me the most money?", {"topic": "profit"}),
    ],
)
def test_shop_questions(parse, text, fields):
    assert parse(text) == {"type": "query", **fields}


@pytest.mark.parametrize(
    "text",
    [
        "yes",
        "confirm",
        "Confirm Asha’s ₹60 payment",
        "2 milk, 1 bread, confirm",
        "2 milk, bread",
        "milk, 1 bread",
        "2 milk,,1 bread",
        "2 milk and 1 unknown",
        "3 eggs and 0 bread",
        "2 milk or 3 milk",
        "2 milk, -3 bread",
        "2 milk and 1 bread, ₹60 UPI",
        "2 milk on credit",
        "2 bread, Asha took 2 milk",
        "Asha paid ₹60, 2 milk",
        "Asha paid ₹60 by cash and ₹50 by UPI",
        "Asha took 2 milk, ₹60 by UPI, rest on credit by cash",
        "2 milk aur 1 bread, 60 UPI se diye, baaki udhaar likh do",
        "Asha ne 2 milk aur 1 bread liya, 60 UPI se nahi diye, baaki udhaar likh do",
        "Asha ne 2 milk aur 1 bread liya, 60 UPI se diye, baaki udhaar likh do, 2 eggs",
        "2 1 L coconut oil",
        "2 boxes of milk",
    ],
)
def test_no_partial_or_ambiguous_intents(parse, text):
    assert parse(text)["type"] == "clarify"


def test_ambiguous_accounts_and_sizes(shop, parse):
    shop["accounts"].append({"id": "a2", "name": "Asha", "kind": "customer"})
    shop["products"].append({"id": "milk2", "name": "Milk 1L", "unit": "carton", "aliases": []})
    assert parse("Asha paid 70")["type"] == "clarify"
    assert parse("2 milk")["type"] == "clarify"
    assert parse("2 milk 500ml")["items"] == [{"item": "milk", "qty": 2}]
    assert parse("2 milk 1 L")["items"] == [{"item": "milk2", "qty": 2}]


def cloud(monkeypatch, *replies):
    events = []
    responses = iter(replies)

    def post(url, **kwargs):
        assert events and isinstance(events[-1], int) and events[-1] > 0
        assert kwargs["headers"] == {"api-subscription-key": "test-only"}
        events.append((url.split(".ai/")[-1], kwargs))
        return httpx.Response(200, request=httpx.Request("POST", url), json=next(responses))

    monkeypatch.setattr(sarvam.httpx, "post", post)
    return events


def completion(action):
    return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(action)}}]}


def test_translation_and_model_budgeted_separately(shop, monkeypatch):
    events = cloud(
        monkeypatch,
        {"translated_text": "What did I make after costs?"},
        completion({"type": "query", "topic": "profit"}),
    )
    result = language.interpret(
        "منافع بتائیں", "ur", shop["products"], shop["accounts"], "test-only", events.append
    )
    assert result == {"type": "query", "topic": "profit"}
    assert len(events) == 4
    assert events[1][0] == "translate" and events[1][1]["json"]["source_language_code"] == "ur-IN"
    assert events[3][0] == "v2/chat/completions"
    request = events[3][1]["json"]
    assert request["model"] == "sarvam-105b" and request["response_format"]["type"] == "json_schema"
    payload = json.loads(request["messages"][1]["content"])
    assert all(set(p) == {"name", "unit", "aliases"} for p in payload["catalogue"])
    assert "Asha" not in request["messages"][1]["content"]


def test_number_drift_stops_after_single_charge(monkeypatch):
    events = cloud(monkeypatch, {"translated_text": "3 milk"})
    with pytest.raises(ValueError, match="Numbers changed"):
        language.interpret("२ दूध", "ne", [], [], "test-only", events.append)
    assert len(events) == 2


@pytest.mark.parametrize(
    "action",
    [
        {"type": "confirm", "token": "x"},
        {"type": "undo"},
        {"type": "query", "topic": "dump_db"},
        {"type": "sale", "items": [{"qty": True, "item": "milk"}]},
        {"type": "sale", "items": [{"qty": 2, "item": "milk", "price": 1}]},
        {"type": "sale", "items": [{"qty": 2, "item": "unknown"}]},
        {"type": "sale", "items": [{"qty": 2, "item": "milk"}], "total": 1},
        {"type": "sale", "items": [{"qty": 3, "item": "milk"}]},
        {"type": "payment", "customer": "Asha", "amount": 2000},
    ],
)
def test_rejects_untrusted_model_data(shop, monkeypatch, action):
    events = cloud(monkeypatch, completion(action))
    result = language.interpret(
        "പാലിന്റെ 2 പാക്കറ്റുകൾ വിറ്റു", "ml", shop["products"], shop["accounts"], "test-only", events.append
    )
    assert result["type"] == "clarify"


def clip(frames=1600, rate=16000, channels=1, width=2):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(width)
        file.setframerate(rate)
        file.writeframes(bytes(frames * channels * width))
    return stream.getvalue()


def test_voice_validates_before_budget_and_sends_clean_wav(monkeypatch):
    original = clip(480000)
    raw = original + b"LIST" + struct.pack("<I", 8) + b"metadata"
    raw = raw[:4] + struct.pack("<I", len(raw) - 8) + raw[8:]
    events = cloud(monkeypatch, {"transcript": "  2 milk  "})
    assert sarvam.transcribe(raw, "or-IN", "test-only", events.append) == "2 milk"
    assert events[0] == 25 and events[1][0] == "speech-to-text"
    assert events[1][1]["files"]["file"][1] == original
    assert events[1][1]["data"] == {"model": "saaras:v4", "mode": "transcribe", "language_code": "od-IN"}


def test_malformed_audio_and_denied_budget_never_sent(monkeypatch):
    events = cloud(monkeypatch)
    for data in (
        b"",
        b"RIFF",
        clip(0),
        clip(480001),
        clip(rate=8000),
        clip(channels=2),
        clip(width=1),
        clip()[:-2],
        clip() + clip(),
        clip()[:40] + struct.pack("<I", 123) + clip()[44:],
    ):
        with pytest.raises(ValueError):
            sarvam.transcribe(data, "en", "test-only", events.append)
    assert not events

    def deny(_):
        raise RuntimeError("no remaining budget")

    with pytest.raises(RuntimeError):
        sarvam.transcribe(clip(), "en", "test-only", deny)
    assert not events


def test_all_language_codes_and_odia():
    assert len(sarvam.LANGUAGES) == 23
    assert len(sarvam.DIRECT) == 11
    assert sarvam.language_code("or-IN") == sarvam.language_code("od") == "od-IN"
    for code in sarvam.LANGUAGES:
        assert sarvam.language_code(code) == code + "-IN"
    with pytest.raises(ValueError):
        sarvam.language_code("fr")


def test_money_and_shelf_protected_during_translation(monkeypatch):
    events = cloud(monkeypatch, {"translated_text": "പാൽ · [[1001]] · [[1002]]"})
    assert (
        sarvam.translate("Milk · ₹28.50 · B2", "en", "ml", "test-only", events.append) == "പാൽ · ₹28.50 · B2"
    )
    assert events[1][1]["json"]["input"] == "Milk · [[1001]] · [[1002]]"


def test_model_maps_canonical_names_without_exposing_balances(monkeypatch, shop):
    events = cloud(
        monkeypatch,
        completion({"type": "sale", "items": [{"qty": 2, "item": "Milk"}, {"qty": 1, "item": "Bread"}]}),
    )
    result = language.interpret(
        "രണ്ട് പാക്കറ്റ് പാലും ഒരു ബ്രെഡും വിറ്റു", "ml", shop["products"], shop["accounts"], "test-only", events.append
    )
    assert result == {"type": "sale", "items": ORDER}
    assert len(events) == 2


@pytest.mark.parametrize(
    "text, action",
    [
        ("Customer selected 2 milk plus 1 bread", {"type": "sale", "items": [ORDER[0]]}),
        ("Customer selected 2 milk plus bread", {"type": "sale", "items": [ORDER[0]]}),
        (
            "UPI collection of ₹60 credited by Asha",
            {"type": "payment", "amount": 60, "method": "cash", "customer": "Asha"},
        ),
        ("Customer selected 2 milk with balance on credit", {"type": "sale", "items": [ORDER[0]]}),
    ],
)
def test_model_cannot_drop_items_or_change_terms(shop, monkeypatch, text, action):
    events = cloud(monkeypatch, completion(action))
    result = language.interpret(text, "en", shop["products"], shop["accounts"], "test-only", events.append)
    assert result["type"] == "clarify"
    assert len(events) == 2
