"""Shopkeeper questions must never replace an open bill or invent a missing filter."""

from copy import deepcopy
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant import language, questions, sarvam
from app.assistant.reports import report_for
from app.shop import domain

DAY = "2026-12-27"


@pytest.fixture
def counter(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "reports.sqlite3"))
    # This fixture exercises the local parser or its legacy provider contract.
    monkeypatch.setenv("TINKILI_INTERPRETER", "offline")
    monkeypatch.setenv("SARVAM_API_KEY", "test-only")
    monkeypatch.setattr(main, "now", lambda: datetime.fromisoformat(DAY).replace(tzinfo=domain.IST))
    monkeypatch.setattr(
        sarvam.httpx, "post", lambda *a, **k: pytest.fail("Unexpected provider call")
    )
    with TestClient(main.app) as client:
        assert client.get("/api/shop").status_code == 200
        yield client


def ask(client, text, **options):
    before = client.get("/api/shop").json()
    response = client.post(
        "/api/plan",
        json={"text": text, "revision": before["revision"], **options},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["kind"] in {"answer", "clarify"} and "token" not in result
    if result["kind"] == "answer":
        assert result["route"] == "local"
    assert client.get("/api/shop").json() == before
    return result


@pytest.mark.parametrize(
    "text",
    [
        "What is the average bill this week?",
        "ഈ ആഴ്ചയിലെ ശരാശരി ബിൽ എത്രയാണ്?",
        "इस हफ्ते का औसत बिल क्या है?",
    ],
)
def test_average_bill_pending_sale_and_period_followup(counter, text):
    preview = counter.post("/api/plan", json={"text": "2 milk", "revision": 0}).json()
    week = ask(counter, text, draft=preview["action"])
    assert week["title"] == "Average bill"
    assert week["lines"][0] == "Last 7 days · ₹60.67"
    assert len(week["chart"]["rows"]) == 7
    today = ask(counter, "What about today?", context=week["context"])
    assert "No completed bills" in today["lines"][-1]
    assert ask(counter, "What about milk?", context=today["context"])["kind"] == "clarify"
    assert counter.post("/api/confirm", json={"token": preview["token"]}).status_code == 200
    after = ask(counter, "What is our average bill value today?")
    assert after["lines"][0] == "Today · ₹56"


@pytest.mark.parametrize(
    "text,lang,title",
    [
        ("What is my stock worth?", "en-IN", "Stock at selling prices"),
        ("എന്റെ സ്റ്റോക്കിന്റെ മൂല്യം എത്രയാണ്?", "ml-IN", "വിൽപ്പന വിലയിലെ സ്റ്റോക്ക് മൂല്യം"),
        ("मेरे स्टॉक का कुल मूल्य क्या है?", "hi-IN", "बिक्री मूल्य पर स्टॉक"),
        ("What is today's average bill?", "hi-IN", "औसत बिल"),
        ("What is today's average bill?", "ml-IN", "ശരാശരി ബിൽ"),
    ],
)
def test_local_report_and_optional_readout_share_display_language(counter, text, lang, title):
    reply = ask(counter, text, lang=lang)
    assert reply["title"] == title
    assert reply["speech"]["lang"] == lang
    assert title in reply["speech"]["text"]


def test_value_counts_only_sellable_unreserved_stock():
    shop = domain.start(True, DAY)
    milk = shop["products"]["milk"]
    milk.update(reserved=4)
    milk["batches"].append(domain.batch(20, "2026-12-26", 2500))
    before = deepcopy(shop)
    value = report_for(shop, {"topic": "stock_value"}, DAY, "en")
    assert value["lines"][0] == "Available stock · ₹4,560"
    assert (
        next(row for row in value["chart"]["rows"] if row["label"] == "Milk")["display"] == "₹140"
    )
    assert shop == before


@pytest.mark.parametrize(
    "text",
    [
        "What should I buy tomorrow?",
        "How much stock do I need for tomorrow?",
        "What should we restock for one day?",
        "നാളെ എന്താണ് വാങ്ങേണ്ടത്?",
        "कल क्या खरीदना चाहिए?",
        "Kal kya kharidna chahiye?",
    ],
)
def test_one_day_forecast_is_distinct_from_default_and_survives_followups(counter, text):
    tomorrow = ask(counter, text)
    assert tomorrow["title"] == "1-day restock estimate"
    assert tomorrow["insight"]["days"] == 1
    assert "Milk × 3" in tomorrow["lines"][0]
    milk = ask(counter, "What about milk?", context=tomorrow["context"])
    assert milk["insight"]["series"] == [{"label": "Milk", "value": 3}]
    week = ask(counter, "7 days", context=milk["context"])
    assert week["insight"]["series"] == [{"label": "Milk", "value": 75}]
    again = ask(counter, "And tomorrow?", context=week["context"])
    assert again["insight"]["series"] == milk["insight"]["series"]
    default = ask(counter, "What should I restock?")
    assert "Milk × 15" in default["lines"][0]


def test_product_graph_and_comparison_keep_their_period(counter):
    graph = ask(counter, "Show me milk sales as a daily graph for seven days.")
    assert graph["insight"]["kind"] == "units" and graph["insight"]["item"] == "milk"
    assert len(graph["insight"]["series"]) == 7 and graph["insight"]["sold"] == 72
    assert graph["insight"]["series"][-1]["value"] is None
    comparison = ask(counter, "Compare this week’s sales with the previous seven days.")
    assert [row["display"] for row in comparison["chart"]["rows"]] == ["₹5,096", "₹4,368"]
    assert any("2026-12-21 to 2026-12-27" in line for line in comparison["lines"])
    assert any("2026-12-14 to 2026-12-20" in line for line in comparison["lines"])
    assert "Incomplete records" in comparison["lines"][-1]


def test_actual_requested_windows_for_expiries_and_unfilled_requests(counter):
    week = ask(counter, "What expires this week?")
    assert week["lines"] == ["2026-12-29 · Bread × 6", "2026-12-30 · Milk × 9"]
    assert "No recorded batch expiry" in ask(counter, "What expires today?")["lines"][0]
    requests = ask(counter, "What did people ask for?")
    assert requests["period"] == "week" and "5 requests" in requests["lines"][0]
    today = ask(counter, "What did people ask for today?")
    assert today["period"] == "day" and today["lines"] == ["No matching records yet."]


@pytest.mark.parametrize(
    "text",
    [
        "What is the price of oat milk?",
        "How much is oat milk?",
        "How many bills were in cash today?",
        "How many bills did Asha have today?",
        "Show me my sales by category",
        "How much stock is left of meat?",
        "What is the stock of meat?",
        "What were the sales of juice this week?",
        "What is the average bill for Asha this week?",
        "What is my average bill for 2024?",
        "What was the average bill in March?",
        "What is the average bill in the last 14 days?",
        "What is the average bill for my other shop?",
        "What is my meat stock worth?",
        "What is my stock worth at cost price?",
        "How much milk should I order for the next five days?",
        "What should I buy tomorrow for 7 days?",
        "What was my net profit today?",
        "Compare this week’s sales with last month",
    ],
)
def test_unsupported_scope_cannot_become_unfiltered_total(counter, text):
    assert ask(counter, text)["kind"] == "clarify"


def test_ambiguous_pack_never_chooses_a_variant():
    shop = domain.start(True, DAY)
    milk = shop["products"]["milk"]
    shop["products"]["other"] = dict(milk, id="other", name="Other 1L", aliases=["milk"])
    action = language.interpret(
        "How much milk should we buy tomorrow?",
        "en",
        list(shop["products"].values()),
        [],
        "",
        lambda _: pytest.fail("Unexpected provider call"),
    )
    assert action["type"] == "clarify" and "exact pack" in action["message"]


def test_model_cannot_silently_drop_comparison_or_use_two_day_default_for_tomorrow():
    assert not questions.matches_window("compare sales with yesterday", {"topic": "revenue"})
    assert not questions.matches_window("what should we buy tomorrow", {"topic": "restock"})
    assert not questions.matches_window("what should we buy for 7 days", {"topic": "restock"})
    assert not questions.matches_window("show last year's margin", {"topic": "margin"})
    assert not questions.matches_window(
        "compare this week with last month",
        {"topic": "revenue", "period": "week", "view": "compare"},
    )
    assert not questions.matches_window("stock last week", {"topic": "stock", "period": "week"})
    assert questions.matches_window(
        "compare sales today with yesterday",
        {"topic": "revenue", "period": "day", "view": "compare"},
    )
    assert questions.matches_window(
        "what should we buy for 7 days", {"topic": "restock", "period": "week"}
    )
