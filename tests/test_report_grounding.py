"""Deterministic report safety tests. Inputs are selections, not live provider responses."""

from copy import deepcopy
from datetime import date, timedelta

import pytest

from app.assistant import learning, routing
from app.assistant.reports import report_for
from app.assistant.schemas import ReportContext
from app.platform.store import SQLiteStore
from app.reports import balances
from app.reports.grounding import explicit_period, follow_up, ground
from app.reports.windows import bounds, comparison
from app.shop import domain

DAY = "2028-03-02"


def query(topic, **kw):
    return {"type": "query", "topic": topic, **kw}


@pytest.fixture
def shop():
    s = domain.start(True, DAY)
    s["days"] = {}
    for i in range(65):
        dt = (date.fromisoformat(DAY) - timedelta(days=i)).isoformat()
        s["days"][dt] = dict(domain.daily(), revenue=(i + 1) * 100, sales=1, profit=20)
    return s


@pytest.mark.parametrize(
    "text,period,expected",
    [
        ("Yesterday's turnover", "yesterday", 2),
        ("What's our revenue this month?", "this_month", 3),
        ("Monthly revenue", "month", 465),
        ("ഈ മാസം എത്ര വിൽപ്പന?", "this_month", 3),
        ("कल की बिक्री", "yesterday", 2),
        ("पिछले महीने की कुल बिक्री?", "last_month", 493),
        ("How are sales this week?", "this_week", 10),
        ("What was our turnover last week?", "last_week", 56),
    ],
)
def test_explicit_ledger_period_overrides_wrong_provider_selection(shop, text, period, expected):
    selected = ground(query("revenue", period="day"), text, shop)
    assert selected["period"] == period
    answer = report_for(shop, selected, DAY, "en-IN")
    assert answer["period"] == period
    assert f"₹{expected}" in answer["lines"][0]
    assert domain.report(shop, DAY, period)["revenue"] == expected


@pytest.mark.parametrize(
    "raw",
    [
        "during 2023",
        "4 days ago",
        "yesterday and today",
        "last 90 days",
        "this month and last week",
        "three weeks ago",
        "day before yesterday",
    ],
)
def test_unsupported_period_does_not_fall_back_to_today(raw):
    with pytest.raises(ValueError):
        explicit_period(raw)


def test_weekend_leap_year_january_and_complete_comparisons(shop):
    assert bounds(DAY, "last_month") == ("2028-02-29", 29)
    assert bounds("2027-01-03", "last_month") == ("2026-12-31", 31)
    assert bounds("2027-01-03", "this_week") == ("2027-01-03", 7)
    assert comparison("2028-03-31", "this_month") == ("2028-03-29", "2028-02-29", 29)
    assert comparison(DAY, "this_week") == ("2028-03-01", "2028-02-23", 3)
    with pytest.raises(ValueError, match="no complete days"):
        comparison("2028-03-01", "this_month")
    card = report_for(shop, query("revenue", period="week", view="compare"), DAY, "en")
    assert [point["value"] for point in card["chart"]["rows"]] == [8400, 3500]
    assert all(DAY not in line for line in card["lines"])


@pytest.mark.parametrize(
    "topic",
    [
        "units",
        "profit",
        "top",
        "items_sold",
        "credit_sales",
        "cash",
        "bills",
        "average_bill",
        "requests",
        "order_placed",
        "units_total",
    ],
)
def test_calendar_context_is_reusable_by_server(shop, topic):
    for period in ("yesterday", "this_month", "last_month", "this_week", "last_week"):
        selected = query(topic, period=period)
        if topic == "units":
            selected["item"] = next(iter(shop["products"]))
        card = report_for(shop, selected, DAY, "ml")
        assert card["kind"] == "answer"
        if card.get("context"):
            ReportContext.model_validate(card["context"])


def test_account_uses_ledger_direction_and_exact_alias(shop):
    shop["accounts"] = {
        "a": dict(
            id="a",
            kind="customer",
            name="Mina Shah",
            balance=3175,
            due=None,
            promise=None,
            aliases=["M.S."],
        ),
        "b": dict(
            id="b", kind="supplier", name="Harbour Foods", balance=10400, due=None, promise=None
        ),
    }
    before = deepcopy(shop)
    for text, key, amount in [
        ("How much does Mina Shah owe me?", "a", "₹31.75"),
        ("How much does M.S. owe me?", "a", "₹31.75"),
        ("What do I owe Harbour Foods?", "b", "₹104"),
    ]:
        result = ground(query("credit", scope="customer"), text, shop)
        assert result == query("credit", **{shop["accounts"][key]["kind"]: key})
        answer = report_for(shop, result, DAY, "en")
        assert amount in str(answer["lines"]) and amount not in answer["readout"]
    for text in (
        "How much do I owe Mina Shah?",
        "How much does Mina Shah Rao owe?",
        "What do I owe Unknown?",
    ):
        with pytest.raises(ValueError):
            ground(query("credit"), text, shop)
    assert shop == before


def test_credit_ordinals_and_details_never_choose_an_unlisted_person(shop):
    ctx = balances.report(shop, {"scope": "customer"}, "en")["context"]
    reply = balances.follow_up("How much exactly?", ctx, shop, "en")
    assert "₹140" in reply["lines"][0]
    listed = balances.follow_up("What are their names?", ctx, shop, "en")
    answer = balances.follow_up(
        "How much does the second person owe?", listed["context"], shop, "en"
    )
    assert answer["kind"] == "clarify"
    assert "only one" in answer["lines"][0] and "₹" not in str(answer)


def test_period_only_follow_up_resolves_latest_item_instead_of_model_guess(shop):
    first, second = list(shop["products"].values())[:2]
    context = ReportContext(kind="units", item=first["id"], period="this_week")
    step = follow_up("And " + second["name"] + "?", context, shop)
    assert step["period"] == "this_week" and step["item"] == second["id"]
    context = ReportContext(kind="units", period=step["period"], item=step["item"])
    changed = follow_up("What about last month?", context, shop)
    assert changed == query("units", item=second["id"], period="last_month")
    stale = query("units", period="day", item=first["id"])
    assert ground(stale, "What about last month?", shop, context) == changed
    assert ground(query("restock"), "restock it for 7 days", shop, context) == query(
        "restock", item=second["id"], period="week"
    )
    assert ground(query("profit", period="day"), "profit?", shop, context)["period"] == "this_week"
    assert not follow_up("add this tomorrow", context, shop)


def test_compound_inventory_and_delivery_limitation(shop):
    ml = "ഇന്ന് എന്തൊക്കെയുണ്ട് സ്റ്റോക്കിൽ? നമ്മൾ എന്താണ് റീഫിൽ ചെയ്യേണ്ടത്?"
    selection = ground(query("stock"), ml, shop)
    assert selection["topic"] == "inventory"
    report = report_for(shop, selection, DAY, "ml")
    assert all("buy" in p and "available" in p for p in report["stockRows"])
    selection = ground(query("order_collected"), "Today's orders delivered", shop)
    delivery = report_for(shop, selection, DAY, "en")
    assert (
        "Home deliveries" in delivery["lines"][0] and "No completed pickups" in delivery["lines"][1]
    )


def test_recipe_requires_temporal_evidence_and_independent_topic_agreement(shop, tmp_path):
    db = SQLiteStore(tmp_path / "questions.sqlite3")
    sid = "demo-" + "7" * 64
    bad = query("revenue", period="day")
    for question in ("Yesterday's sales", "ഇന്നലെ എത്ര വിറ്റു?", "Monthly turnover"):
        assert not learning.suggest(db, sid, question, "test", bad, "en")
    assert not learning.suggest(
        db, sid, "ഇന്ന് എത്ര വിറ്റു?", "test", query("revenue", period="week"), "ml"
    )
    assert not routing._corroborated("what is our average bill today?", bad)
    assert not routing._corroborated("Where are the closest stores?", query("advice"))
    assert not learning.list_rules(db, sid)["rules"]
    with pytest.raises(ValueError):
        ground(query("advice"), "Where are the closest stores?", shop)
    rule = learning.suggest(
        db,
        sid,
        "What was yesterday’s turnover?",
        "test",
        query("revenue", period="yesterday"),
        "en",
    )
    assert rule and learning.approve(db, sid, rule)
    assert (
        learning.lookup(db, sid, "What was yesterday’s turnover?", "new-test-key")["period"]
        == "yesterday"
    )


def test_forecast_uses_only_complete_in_stock_history_and_separates_demand(shop):
    fixture = domain.start(True, DAY)
    assert any(
        domain.estimate(fixture, pack, DAY, 7).method == "weekday"
        for pack in fixture["products"].values()
    )
    pack = next(iter(shop["products"].values()))
    pack["since"] = "2027-01-01"
    for row in shop["days"].values():
        row["units"][pack["id"]] = 4
    shop["days"][DAY]["units"][pack["id"]] = 900
    selection = ground(query("units", item=pack["id"]), "How many will we sell next month?", shop)
    assert selection["topic"] == "forecast" and selection["period"] == "next_month"
    result = report_for(shop, selection, DAY, "en")
    assert "2028-04-01 to 2028-04-30" in result["lines"][0]
    assert result["chart"]["rows"][0]["value"] == 120
    shop["days"].clear()
    missing = report_for(shop, selection, DAY, "en")
    assert missing["chart"]["rows"][0]["value"] is None


def test_merchant_can_remove_own_rules_only_and_never_override_moderation(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "memory.sqlite"))
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with TestClient(main.app) as merchant:
        db = main.app.state.db
        shop_id = merchant.get("/api/shop").json()["shopId"]
        rule = learning.suggest(db, shop_id, "Today's totals", "test", query("revenue"), "en")
        assert merchant.get("/api/remember").json() == {"rules": []}
        assert merchant.post("/api/remember", json={"id": rule}).status_code == 200
        public = merchant.get("/api/remember").json()["rules"]
        assert len(public) == 1 and public[0]["id"] == rule and public[0]["topic"] == "revenue"
        assert all(
            k not in str(public) for k in ["Today's totals", "fingerprint", "actor", "recipe"]
        )
        alt = {"x-tinkili-catalogue": "green"}
        assert merchant.get("/api/remember", headers=alt).json() == {"rules": []}
        assert merchant.post("/api/forget", json={"id": rule}, headers=alt).status_code == 404
        assert merchant.post("/api/forget", json={"id": rule, "shop": shop_id}).status_code == 422
        assert merchant.post("/api/forget", json={"id": rule}).json() == {"rules": []}
        assert learning.lookup(db, shop_id, "Today's totals", "test") is None
        blocked = learning.suggest(db, shop_id, "Sales today", "test", query("revenue"), "en")
        learning.moderate(db, shop_id, blocked, "disabled", "op-1234567890ab")
        assert merchant.post("/api/forget", json={"id": blocked}).status_code == 404
        assert learning.list_rules(db, shop_id)["rules"][0]["status"] == "disabled"


def test_rank_profit_from_recorded_margins_and_never_invent_a_winner(shop):
    previous = ReportContext(kind="profit", period="this_week")
    selected = ground(query("highest_profit"), "Which item made most of it?", shop, previous)
    assert selected["period"] == "this_week"
    a, b = list(shop["products"])[:2]
    shop["days"][DAY].update(units={a: 10, b: 1}, margins={a: 355, b: 875})
    card = report_for(shop, selected, DAY, "en")
    assert card["context"]["item"] == b and card["chart"]["rows"][0]["display"] == "₹8.75"
    assert card["window"] == dict(
        start="2028-02-28", end=DAY, days=4, recorded=4, includesToday=True
    )
    previous = ReportContext.model_validate(card["context"])
    low = ground(query("lowest_profit", item=b), "and the least?", shop, previous)
    assert report_for(shop, low, DAY, "en")["context"]["item"] == a
    shop["days"][DAY]["margins"][a] = 875
    tie = report_for(shop, selected, DAY, "en")
    assert "item" not in tie["context"] and len(tie["chart"]["rows"]) == 2
    shop["days"][DAY]["unknown"] = 1
    with pytest.raises(ValueError, match="purchase costs"):
        report_for(shop, selected, DAY, "en")
