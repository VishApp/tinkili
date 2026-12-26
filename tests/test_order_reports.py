from types import SimpleNamespace

import pytest

from app.orders import metrics, questions, reports
from app.shop.domain import start

DAY = "2026-12-27"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("how many orders have yet to be picked up", "order_ready"),
        ("आज कितने ऑर्डर पिकअप के लिए तैयार हैं", "order_ready"),
        ("how many orders do i need to pack", "order_to_pack"),
        ("how many orders are being packed", "order_packing"),
        ("today orders got packed", "order_packed"),
        ("how many orders did we pack today", "order_packed"),
        ("aaj kitne orders pack hue", "order_packed"),
        ("how many orders did we receive today", "order_placed"),
        ("how many orders were picked up", "order_collected"),
        ("what was the amount collected today", None),
        ("how much debt did i collect today", None),
        ("what should i order next week", None),
        ("how much milk should i order", None),
        ("add a pack of rice", None),
    ],
)
def test_open_work_and_completed_work_are_distinct(text, expected):
    prior = SimpleNamespace(kind="order_packed", period="day")
    assert (questions.select(text, prior) or {}).get("topic") == expected


def test_board_eviction_keeps_daily_counts_without_customer_data():
    shop = start(True, DAY)
    old = {
        "createdAt": "2026-12-26T23:58:00+05:30",
        "readyAt": "2026-12-26T23:59:00+05:30",
        "completedAt": "2026-12-27T00:01:00+05:30",
        "customer": "Private",
        "status": "completed",
    }
    shop["orders"]["one"] = old
    shop["days"][DAY] = {"pickups": 42}
    before = metrics.counts_for(shop, DAY, DAY, DAY)
    metrics.archive(shop, shop["orders"].pop("one"), DAY)
    assert metrics.counts_for(shop, DAY, DAY, DAY) == before == {"order_collected": 1}
    assert shop["orderArchive"] == {
        "2026-12-26": {"order_placed": 1, "order_packed": 1},
        DAY: {"order_collected": 1},
    }


def test_legacy_packing_day_is_unknown_on_both_sides_of_midnight():
    shop = start(True, DAY)
    shop["orders"]["legacy"] = {
        "createdAt": "2026-12-26T23:55:00+05:30",
        "completedAt": "2026-12-27T00:10:00+05:30",
        "status": "completed",
    }
    for period in ("yesterday", "day"):
        answer = reports.render(shop, {"topic": "order_packed", "period": period}, DAY, "en")
        assert answer["chart"]["rows"][1]["value"] is None
        assert "incomplete" in answer["lines"][0]
        assert "· 0" not in answer["title"]
