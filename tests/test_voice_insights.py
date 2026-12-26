from copy import deepcopy

import pytest

from app.assistant import language
from app.reports.answers import answer
from app.shop import domain

DAY = "2027-01-03"


def parse(shop, text):
    return language.interpret(
        text,
        "en",
        list(shop["products"].values()),
        [],
        "unused",
        lambda _: pytest.fail("A local question used the provider"),
    )


@pytest.mark.parametrize("topic", ["today", "revenue"])
def test_day_graph_reconciles_payments_without_double_counting_pickups_or_collections(topic):
    shop = domain.start(False, DAY)
    shop["days"][DAY] = dict(
        domain.daily(),
        sales=4,
        revenue=12345,
        cash=2345,
        upi=3000,
        online=4000,
        credit=3000,
        pickupRevenue=4000,
        collected=7500,
        unknown=1,
        profit=-125,
    )
    before = deepcopy(shop)
    result = answer(shop, {"topic": topic}, DAY)
    assert result["insight"] == {
        "kind": "sales",
        "period": "day",
        "series": [
            {"label": "Cash", "value": 23.45},
            {"label": "UPI", "value": 30},
            {"label": "Online", "value": 40},
            {"label": "Credit", "value": 30},
        ],
        "revenue": 123.45,
        "profit": -1.25,
        "profitKnown": False,
    }
    assert shop == before


@pytest.mark.parametrize(
    "text, period, length, first",
    [
        ("Graph of sales this week", "week", 7, "28 Dec"),
        ("Show a graph of sales for the last 30 days", "month", 30, "05 Dec"),
        ("Sales in the last thirty days", "month", 30, "05 Dec"),
    ],
)
def test_series_includes_recorded_zero_and_missing_dates_across_new_year(
    text, period, length, first
):
    shop = domain.start(False, DAY)
    shop["days"] = {
        "2026-12-04": dict(domain.daily(), sales=1, revenue=50000),
        "2026-12-31": dict(domain.daily(), sales=1, revenue=750),
        "2027-01-01": dict(domain.daily(), collected=400),
        DAY: dict(domain.daily(), sales=1, revenue=125),
        "2027-01-04": dict(domain.daily(), sales=1, revenue=80000),
    }
    insight = answer(shop, parse(shop, text), DAY)["insight"]
    assert insight["period"] == period
    assert len(insight["series"]) == length
    assert insight["series"][0] == {"label": first, "value": None}
    assert insight["series"][-4:] == [
        {"label": "31 Dec", "value": 7.5},
        {"label": "01 Jan", "value": 0},
        {"label": "02 Jan", "value": None},
        {"label": "03 Jan", "value": 1.25},
    ]
    assert insight["revenue"] == 8.75
    assert insight["profitKnown"] is True


@pytest.mark.parametrize(
    "text, period, length",
    [
        ("Show a graph of profit for the last 30 days", "month", 30),
        ("Show me gross profit this week", "week", 7),
        ("What was the profit on this week's sales?", "week", 7),
    ],
)
def test_profit_trend_shows_losses_and_hides_partial_cost_days(text, period, length):
    shop = domain.start(False, DAY)
    shop["days"] = {
        "2026-12-31": dict(domain.daily(), sales=1, revenue=10000, profit=-425),
        "2027-01-01": dict(domain.daily(), sales=1, revenue=5000, profit=2000, unknown=1),
        DAY: dict(domain.daily(), sales=1, revenue=9000, profit=4250),
    }
    insight = answer(shop, parse(shop, text), DAY)["insight"]
    assert insight["metric"] == "profit" and insight["period"] == period
    assert len(insight["series"]) == length
    assert insight["series"][-4:] == [
        {"label": "31 Dec", "value": -4.25},
        {"label": "01 Jan", "value": None},
        {"label": "02 Jan", "value": None},
        {"label": "03 Jan", "value": 42.5},
    ]
    assert insight["profitKnown"] is False
    sales = answer(shop, {"topic": "revenue", "period": period}, DAY)["insight"]
    assert "metric" not in sales
    assert sales["series"][-3]["value"] == 50


def test_daily_profit_does_not_show_cash_and_credit_as_profit():
    shop = domain.start(False, DAY)
    shop["days"][DAY] = dict(domain.daily(), sales=1, revenue=10000, cash=10000, profit=-425)
    result = answer(shop, parse(shop, "What was today's profit?"), DAY)
    assert "Gross loss · ₹4.25" in result["lines"]
    assert "insight" not in result


@pytest.mark.parametrize(
    "text",
    [
        "What should I restock for the next 30 days?",
        "What should we buy for the next thirty days?",
        "How much stock do I need for the next 30 days?",
        "Give me a 30-day restock plan based on sales",
        "Help me with restocking for the coming month",
        "Agle 30 din ke liye kya kharidna chahiye?",
        "अगले ३० दिनों के लिए क्या खरीदना चाहिए?",
        "അടുത്ത 30 ദിവസത്തേക്ക് എന്തൊക്കെ വാങ്ങണം?",
    ],
)
def test_local_restock_estimate_preserves_two_day_watches(text):
    shop = domain.start(True, DAY)
    shop["shopping"] = {"milk": {"watch": True}}
    before = deepcopy(shop)
    action = parse(shop, text)
    assert action == {"type": "query", "topic": "restock", "period": "month"}
    result = answer(shop, action, DAY)
    assert result["kind"] == "answer"
    assert "Buy in stages" in result["lines"][0]
    assert result["insight"]["kind"] == "restock"
    assert result["insight"]["days"] == 30
    estimates = {row["label"]: row["value"] for row in result["insight"]["series"]}
    assert all(row["value"] > 0 for row in result["insight"]["series"][:5])
    assert estimates["Milk"] == 351
    assert estimates["Tea"] == 0
    assert shop == before
    assert domain.view(shop, DAY)["buy"][0]["qty"] == 15
    default = answer(shop, parse(shop, "What should I restock?"), DAY)
    assert "insight" not in default and "Milk × 15" in default["lines"][0]
    assert parse(shop, "Buy 30 milk") == {"type": "buy", "item": "milk", "qty": 30}


def test_restock_for_wrong_pack_size_asks_for_clarification():
    shop = domain.start(True, DAY)
    result = parse(shop, "How much 1 litre milk should I buy for the next 30 days?")
    assert result["type"] == "clarify"
    assert "size" in result["message"]


@pytest.mark.parametrize(
    "text",
    [
        "How much blue milk should I order for next month?",
        "अगले महीने कितना दूध खरीदना चाहिए?",
        "അടുത്ത മാസം എത്ര പാൽ വാങ്ങണം?",
    ],
)
def test_single_pack_uses_only_complete_recorded_in_stock_days_and_free_units(text):
    shop = domain.start(True, DAY)
    milk = shop["products"]["milk"]
    milk.update(
        firstFull="2026-12-28",
        gaps=["2026-12-29"],
        reserved=2,
        batches=[domain.batch(7, DAY, 2500), domain.batch(5, "2027-01-02", 2500)],
    )
    shop["days"] = {
        domain.day_after(DAY, -offset): dict(domain.daily(), sales=1, units={"milk": qty})
        for offset, qty in [(0, 50), (1, 1), (3, 0), (4, 2), (5, 50), (6, 2), (7, 50)]
    }
    action = parse(shop, text)
    assert action["item"] == "milk"
    result = answer(shop, action, DAY)
    assert result["insight"]["series"] == [{"label": "Milk", "value": 33}]
    assert "5 sold in 4 full days" in result["lines"][-1]
    assert "38 projected, 5 available" in result["lines"][-1]


@pytest.mark.parametrize("unavailable", ["empty", "today", "new", "stockout"])
def test_missing_product_history_has_no_numeric_recommendation(unavailable):
    shop = domain.start(True, DAY)
    milk = shop["products"]["milk"]
    if unavailable == "empty":
        shop["days"] = {}
    elif unavailable == "today":
        shop["days"] = {DAY: dict(domain.daily(), sales=1, units={"milk": 5})}
    elif unavailable == "new":
        milk["firstFull"] = DAY
    else:
        milk["outOn"] = domain.day_after(DAY, -30)
    result = answer(shop, parse(shop, "Restock milk for 30 days"), DAY)
    assert result["insight"]["series"] == [{"label": "Milk", "value": None}]
    assert "No estimate yet" in result["lines"][0]
