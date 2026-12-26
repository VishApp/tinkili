from copy import deepcopy
from types import SimpleNamespace

import pytest

from app import main
from app.assistant import sarvam, spoken
from app.assistant.reports import report_for
from app.reports import stock_language
from app.shop import domain

DAY = "2026-12-26"


def localized(shop, lang, topic, **fields):
    spec = dict(type="query", topic=topic, **fields)
    raw = report_for(shop, spec, DAY, "en")
    before = deepcopy(raw)
    result = stock_language.localize(raw, lang, shop, spec, DAY)
    assert raw == before
    assert result["original"] == "\n".join([raw["title"], *raw["lines"]])
    assert all(result[k] == v for k, v in raw.items() if k not in ("lines", "title"))
    assert sarvam.matches_script(result["title"], lang)
    assert len(set(result["lines"])) == len(result["lines"])
    speech = spoken.offer(
        result, lang, SimpleNamespace(role="owner", uid="test", shop_id="shop"), "test"
    )
    assert sarvam.matches_script(speech["speech"]["text"], lang)
    assert speech["speech"]["lang"] == sarvam.language_code(lang)
    return result


@pytest.mark.parametrize("lang", ["ml-IN", "hi", "hinglish"])
@pytest.mark.parametrize(
    ("period", "span", "qty"), [("day", 2, 15), ("week", 7, 75), ("month", 30, 351)]
)
def test_inventory_and_restock_use_same_forecast_and_explicit_pack(lang, period, span, qty):
    shop = domain.start(True, DAY)
    before = deepcopy(shop)
    inventory = localized(shop, lang, "inventory", item="milk", period=period)
    assert len(inventory["stockRows"]) == 1
    row = inventory["stockRows"][0]
    assert row["available"] == 9 and row["buy"] == qty
    assert "9" in inventory["lines"][0]
    assert str(span) in inventory["lines"][1] and str(qty) in inventory["lines"][1]
    restock = localized(shop, lang, "restock", item="milk", period=period)
    assert str(span) in restock["title"]
    assert str(qty) in " ".join(restock["lines"][:2])
    if period != "day":
        assert restock["insight"]["series"] == [{"label": "Milk", "value": qty}]
    assert shop == before


@pytest.mark.parametrize("lang", ["ml", "hi-IN"])
def test_stock_only_available_quantity_excludes_reserved_and_expired(lang):
    shop = domain.start(True, DAY)
    milk = shop["products"]["milk"]
    milk["name"] = "FreshCo 500 ml"
    milk["reserved"] = 2
    milk["batches"].append(domain.batch(20, "2026-12-25", 2300))
    stock = localized(shop, lang, "stock", item="milk")
    assert len(stock["lines"]) == 1
    line = stock["lines"][0]
    assert all(value in line for value in ("7", "₹28", "FreshCo 500 ml", "B2"))
    milk["reserved"] = 9
    assert "FreshCo" in localized(shop, lang, "out")["lines"][0]


@pytest.mark.parametrize("lang", ["ml", "hi"])
def test_missing_history_is_distinct_from_zero_and_empty_shop(lang):
    shop = domain.start(True, DAY)
    shop["days"] = {}
    no_data = localized(shop, lang, "inventory")
    assert all(row["buy"] is None for row in no_data["stockRows"])
    unknown = localized(shop, lang, "restock", period="week")
    assert all(x["value"] is None for x in unknown["insight"]["series"])
    assert no_data["lines"][1] == unknown["lines"][0]
    yesterday = domain.day_after(DAY, -1)
    shop["days"][yesterday] = domain.daily()
    enough = localized(shop, lang, "restock", period="week")
    assert all(x["value"] == 0 for x in enough["insight"]["series"])
    assert enough["lines"][0] != unknown["lines"][0]
    for topic in ("stock", "inventory", "restock", "out"):
        empty = localized(domain.start(False, DAY), lang, topic)
        assert len(empty["lines"]) == 1


@pytest.mark.parametrize("lang", ["ml-IN", "hi-IN"])
def test_units_exact_pack_and_comparison_use_current_shop_only(lang):
    shop = domain.start(True, DAY)
    shop["days"][DAY] = dict(domain.daily(), units={"milk": 3, "tea": 45})
    units = localized(shop, lang, "units", item="milk")
    assert "3" in units["title"] and "45" not in units["title"]
    assert units["insight"]["sold"] == 3
    comparison = localized(shop, lang, "units", item="milk", view="compare")
    assert [row["value"] for row in comparison["chart"]["rows"]] == [12, 3]
    assert "3" in comparison["lines"][0] and "12" in comparison["lines"][1]
    assert "9" in comparison["lines"][2]
    assert "12" in localized(shop, lang, "units", item="milk", period="yesterday")["lines"][0]
    total = localized(shop, lang, "units_total", period="day")
    assert "48" in total["lines"][0]
    shop["days"].clear()
    missing = localized(shop, lang, "units", item="milk", view="compare")
    assert all(row["value"] is None for row in missing["chart"]["rows"])


def test_no_changes_for_unsupported_language_other_topics_or_pretranslated_answers():
    shop = domain.start(True, DAY)
    spec = {"type": "query", "topic": "inventory"}
    plan = report_for(shop, spec, DAY, "en")
    for lang in ("en", "ta", "kn"):
        assert stock_language.localize(plan, lang, shop, spec, DAY) is plan
    for other in ({"kind": "review"}, {"kind": "answer", "original": "already localized"}):
        assert stock_language.localize(other, "ml", shop, spec, DAY) is other
    assert stock_language.localize(plan, "hi", shop, {"topic": "profit"}, DAY) is plan


@pytest.mark.parametrize(("reply", "script"), [("ml-IN", "പാൽ"), ("hi-IN", "दूध")])
def test_english_screen_independent_voice_no_translation_call(tmp_path, monkeypatch, reply, script):
    from fastapi.testclient import TestClient

    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "stock.sqlite3"))
    # This fixture exercises the local parser or its legacy provider contract.
    monkeypatch.setenv("TINKILI_INTERPRETER", "offline")
    monkeypatch.setenv("SARVAM_API_KEY", "test-only")
    monkeypatch.setattr(
        sarvam.httpx, "post", lambda *a, **k: pytest.fail("Unexpected provider call")
    )
    with TestClient(main.app) as client:
        assert client.get("/api/shop").status_code == 200
        request = dict(
            revision=0,
            text="ഇന്ന് എന്തൊക്കെയുണ്ട് സ്റ്റോക്കിൽ? നമ്മൾ എന്താണ് റീഫിൽ ചെയ്യേണ്ടത്?",
            lang="en-IN",
            inputLang="ml-IN",
            replyLang=reply,
        )
        response = client.post("/api/plan", json=request)
        assert response.status_code == 200, response.text
        plan = response.json()
        assert plan["title"] == "Stock & restock"
        assert plan["speech"]["lang"] == reply and script in plan["speech"]["text"]
        assert "15" in plan["speech"]["text"] and plan["stockRows"][0]["buy"] == 15
        local = client.post("/api/plan", json={**request, "lang": reply}).json()
        assert local["title"] != plan["title"] and local["stockRows"] == plan["stockRows"]
        assert local["speech"]["text"] == plan["speech"]["text"]
        assert client.get("/api/shop").json()["revision"] == 0


def test_long_brand_names_keep_complete_records_and_a_short_local_summary():
    shop = domain.start(True, DAY)
    for i, pack in enumerate(shop["products"].values()):
        pack["name"] = str(i) + "A" * 89
        pack["shelf"] = "B" * 46
    result = localized(shop, "ml", "inventory", period="month")
    assert len(result["readout"]) < 320
    assert len(result["stockRows"]) == 7
    assert shop["products"]["milk"]["name"] in result["lines"][1]
    assert len(localized(shop, "hi", "stock")["readout"]) < 320


@pytest.mark.parametrize("lang", ["en-IN", "ml", "hi", "hinglish"])
def test_stock_audio_includes_last_product_and_excludes_reserved_stock(lang):
    shop = domain.start(True, DAY)
    shop["products"]["milk"]["reserved"] = 2
    spec = dict(type="query", topic="stock")
    user = SimpleNamespace(role="owner", uid="test", shop_id="shop")
    raw = report_for(shop, spec, DAY, "en")
    plan = stock_language.localize(raw, lang, shop, spec, DAY)
    text = spoken.offer(plan, lang, user, "test")["speech"]["text"]
    assert "7 " in text and "Biscuits, 25" in text and "₹" not in text
    assert len(plan["lines"]) == 7
    for pack in shop["products"].values():
        pack["name"] += " Premium Local Family Size Value Pack" * 2
    raw = report_for(shop, spec, DAY, "en")
    plan = stock_language.localize(raw, lang, shop, spec, DAY)
    summary = spoken.offer(plan, lang, user, "test")["speech"]["text"]
    assert len(summary) < 320 and "7" in summary and "Premium" not in summary
