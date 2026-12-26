import json
from copy import deepcopy
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main, studio
from app.assistant import language, learning, sarvam
from app.reports import analysis_reports
from app.reports.answers import answer
from app.shop import domain

DAY = "2026-12-26"
MALAYALAM = "ഇന്ന് എന്തൊക്കെയുണ്ട് സ്റ്റോക്കിൽ? നമ്മൾ എന്താണ് റീഫിൽ ചെയ്യേണ്ടത്?"


def parse(text):
    s = domain.view(domain.start(True, DAY), DAY)
    return language.interpret(
        text, "en", s["products"], [], "", lambda cost: pytest.fail("Not local")
    )


@pytest.mark.parametrize(
    ("text", "topic"),
    [
        (MALAYALAM, "inventory"),
        ("ഇന്ന് എന്തൊക്കെ സ്റ്റോക്ക് ഉണ്ട് എന്തൊക്കെ റീഫിൽ ചെയ്യണം", "inventory"),
        ("ഇന്ന് എന്തൊക്കെയുണ്ട് സ്റ്റോക്കിൽ", "stock"),
        ("നമ്മൾ എന്താണ് റീഫിൽ ചെയ്യേണ്ടത്", "restock"),
        ("ഇന്ന് എന്തൊക്കെ വിറ്റു?", "items_sold"),
        ("ഇന്ന് ഏറ്റവും കൂടുതൽ വിറ്റത് എന്താണ്?", "top"),
        ("ഇന്ന് ഏറ്റവും കുറഞ്ഞ വിൽപ്പനയുള്ള സാധനങ്ങൾ ഏതൊക്കെയാണ്?", "slow"),
        ("ഇന്ന് എത്ര പാക്കറ്റ് മിൽക്ക് വിറ്റു?", "units"),
        ("ഇന്നത്തെ പാലിന്റെ വിൽപ്പന എത്ര?", "units"),
        ("ഇന്നത്തെ വിൽപ്പനയിൽ എത്ര ലാഭം കിട്ടി?", "profit"),
        ("എന്റെ കടയിൽ എത്ര കടം ബാക്കിയുണ്ട്?", "credit"),
        ("എന്താണ് പാലിന്റെ വില?", "price"),
        ("What all things are in stock today, what should we refill?", "inventory"),
        ("What should I restock for 2 days?", "restock"),
        ("What items did we sell today?", "items_sold"),
        ("Which items have zero sales today?", "unsold"),
        ("Which items are out of stock?", "out"),
        ("What were today's online sales?", "online"),
        ("How many bills did we make today?", "bills"),
        ("आज स्टॉक में क्या बचा है, क्या खरीदना चाहिए?", "inventory"),
        ("आज सबसे ज्यादा क्या बिका?", "top"),
        ("Aaj stock mein kya bacha hai, kya kharidna chahiye?", "inventory"),
        ("Innu stockil enthokke undu, entha refill cheyyendathu?", "inventory"),
        ("What about meat sales?", "clarify"),
        ("ഇന്നത്തെ മീറ്റിന്റെ വിൽപ്പന എത്ര?", "clarify"),
        ("ഇന്ന് പാലും ബ്രെഡും എത്ര വിറ്റു?", "clarify"),
        ("How many packets of meat left in stock?", "clarify"),
        ("How much oat milk do I have in stock?", "clarify"),
        ("What is the stock of milk yesterday?", "clarify"),
        ("How much profit from meat today?", "clarify"),
        ("How much profit from milk and bread today?", "clarify"),
    ],
)
def test_natural_reports(text, topic):
    action = parse(text)
    assert action.get("topic", action["type"]) == topic
    assert action["type"] in {"query", "clarify"}


@pytest.mark.parametrize(
    ("text", "days"),
    [
        ("What should I buy for the next seven days?", 7),
        ("Which items are in stock and what should I restock for the next 30 days?", 30),
    ],
)
def test_requested_horizon_and_full_day_history(text, days):
    s = domain.start(True, DAY)
    request = parse(text)
    response = answer(s, request, DAY)
    if days == 30:
        assert response["stockRows"][0]["buy"] == 351
    else:
        assert response["insight"]["series"][0]["value"] == 75
    s["days"] = {}
    response = answer(s, parse(MALAYALAM), DAY)
    assert "full day" in response["lines"][1]
    assert all(r["buy"] is None for r in response["stockRows"])
    assert "full day" in answer(s, {"topic": "restock"}, DAY)["lines"][0]


@pytest.fixture
def counter(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    # This fixture exercises the local parser or its legacy provider contract.
    monkeypatch.setenv("TINKILI_INTERPRETER", "offline")
    monkeypatch.setenv("SARVAM_API_KEY", "test-fixture")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "shop.sqlite"))
    monkeypatch.setattr(main, "now", lambda: datetime.fromisoformat(DAY).replace(tzinfo=domain.IST))
    with TestClient(main.app) as client:
        assert client.get("/api/shop").status_code == 200
        yield client


def request(client, text, **options):
    revision = client.get("/api/shop").json()["revision"]
    r = client.post("/api/plan", json=dict(revision=revision, text=text, **options))
    assert r.status_code == 200
    return r.json()


def test_stock_answers_cross_tabs_hold_bill_and_keep_product(counter):
    pending = request(counter, "2 milk")
    report = request(
        counter,
        MALAYALAM,
        lang="en-IN",
        inputLang="ml-IN",
        context={"kind": "sales", "period": "day"},
        draft=pending["action"],
    )
    assert report["title"] == "Stock & restock"
    assert report["route"] == "local" and "token" not in report
    assert report["speech"]["lang"] == "en-IN"
    assert "7 of 7" in report["speech"]["text"] and "Milk 15" in report["speech"]["text"]
    milk = request(counter, "What about milk?", context=report["context"])
    assert len(milk["stockRows"]) == 1
    week = request(counter, "7 days", context=milk["context"])
    assert week["stockRows"][0]["buy"] == 75 and len(week["stockRows"]) == 1
    assert counter.get("/api/shop").json()["revision"] == 0
    assert counter.post("/api/confirm", json={"token": pending["token"]}).status_code == 200


def test_provider_selection_is_recomputed_and_approval_is_isolated(counter, monkeypatch):
    question = "What is a typical receipt worth today?"
    calls = []

    def complete(url, **kwargs):
        payload = kwargs["json"]
        calls.append(payload)
        assert payload["model"] == "sarvam-105b"
        assert payload["response_format"]["json_schema"]["name"] == "shop_report"
        data = json.loads(payload["messages"][1]["content"])
        assert data["catalogue"] == [] and "Asha" not in str(data)
        intent = dict(type="query", topic="average_bill", item="ALL", period="day", view="auto")
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": json.dumps(intent)}}]},
        )

    monkeypatch.setattr(sarvam.httpx, "post", complete)
    first = request(counter, question)
    assert first["route"] == "model" and "No data" in first["lines"][0]
    sid = counter.get("/api/shop").json()["shopId"]
    assert request(counter, question)["route"] == "model"
    assert len(calls) == 2
    key = first["suggestion"]
    with TestClient(main.app) as other:
        other.get("/api/shop")
        assert other.post("/api/remember", json={"id": key}).status_code == 409
    assert counter.post("/api/remember", json={"id": key}).status_code == 200
    assert counter.post("/api/remember", json={"id": key, "topic": "sale"}).status_code == 422
    for command, expected in [("2 milk", "₹56"), ("1 bread", "₹48")]:
        sale = request(counter, command)
        assert counter.post("/api/confirm", json={"token": sale["token"]}).status_code == 200
        next_report = request(counter, question.lower().strip("?"))
        assert next_report["route"] == "remembered"
        assert expected in next_report["lines"][0]
        assert len(calls) == 2
    learning.moderate(main.app.state.db, sid, key, "approved", "op-" + "a" * 12, "revenue")
    assert request(counter, question)["title"] == "Today · 2 bills"
    learning.moderate(main.app.state.db, sid, key, "disabled", "op-" + "a" * 12)
    assert request(counter, question)["route"] == "model" and len(calls) == 3


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "sale", "items": [{"item": "milk", "qty": 2}]},
        {"type": "query", "topic": "stock", "item": "Milk"},
        {"type": "query", "topic": "revenue", "total": 100},
        {"type": "query", "topic": "revenue", "view": "<script>"},
        {"type": "query", "topic": "revenue", "period": "year"},
        {"type": "query", "topic": "query_all_shops"},
    ],
)
def test_no_fabricated_products_writes_or_unsupported_views(counter, monkeypatch, bad):
    def complete(*args, **kwargs):
        return {"choices": [{"message": {"content": json.dumps(bad)}}]}

    monkeypatch.setattr(sarvam, "post", complete)
    before = counter.get("/api/shop").json()
    result = request(counter, "Which shelves need attention?")
    assert result["kind"] == "clarify" and "token" not in result and "suggestion" not in result
    assert counter.get("/api/shop").json() == before


def test_read_only_calculations_and_missing_history():
    shop = domain.start(True, DAY)
    shop["days"][DAY] = dict(domain.daily(), revenue=10001, profit=5000, sales=2, unknown=1)
    before = deepcopy(shop)

    def chart(topic, **spec):
        return analysis_reports.render(shop, dict(topic=topic, **spec), DAY)

    assert "₹50.01" in chart("average_bill")["lines"][0]
    assert "No data" in chart("margin")["lines"][0]
    assert len(chart("stock_value")["chart"]["rows"]) == 7
    result = chart("revenue", view="compare")
    assert result["chart"]["rows"][1]["display"] == "₹100.01"
    assert shop == before
    del shop["days"][domain.day_after(DAY, -1)]
    assert "Incomplete" in chart("revenue", view="compare")["lines"][-1]


def test_rule_endpoint_is_operator_only(counter):
    sid = counter.get("/api/shop").json()["shopId"]
    assert counter.get("/api/studio/rules", params={"shop": sid}).status_code == 404
    private = TestClient(studio.app, headers={"X-Tinkili-Studio": "1"})
    try:
        assert private.get("/api/studio/rules", params={"shop": sid}).status_code == 401
        assert (
            private.post(
                "/api/studio/rules", json={"shop": sid, "id": "0" * 32, "status": "approved"}
            ).status_code
            == 401
        )
    finally:
        private.close()


@pytest.mark.parametrize(
    ("text", "topic", "item", "period"),
    [
        ("Compare sales of oat milk to yesterday", "units", "Milk", "day"),
        ("Compare meat sales with yesterday", "revenue", "ALL", "day"),
        ("How much profit did we make yesterday?", "profit", "ALL", "day"),
        ("Average bill over the last 14 days", "average_bill", "ALL", "week"),
    ],
)
def test_omitted_product_and_time_filters_never_learn(
    counter, monkeypatch, text, topic, item, period
):
    spec = dict(
        type="query",
        topic=topic,
        period=period,
        item=item,
        view="compare" if text.startswith("Compare") else "auto",
    )

    def complete(*args, **kwargs):
        return {"choices": [{"message": {"content": json.dumps(spec)}}]}

    monkeypatch.setattr(sarvam, "post", complete)
    result = request(counter, text)
    assert result["kind"] == "clarify" and "suggestion" not in result
