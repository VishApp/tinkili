from copy import deepcopy
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant import language, receiving
from app.shop import domain

DAY = "2026-12-27"


@pytest.fixture
def catalog(monkeypatch):
    monkeypatch.setattr(language, "_today", lambda: date.fromisoformat(DAY))
    shop = domain.view(domain.start(True, DAY), DAY)
    return language.Catalog(shop["products"], shop["accounts"])


def test_repeating_delivery_preserves_details_until_confirmed(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "shop.db"))
    with TestClient(main.app) as client:

        def ask(text, previous=None):
            request = {"revision": 0, "text": text}
            if previous:
                request["receipt"] = previous["receipt"]
            return client.post("/api/plan", json=request).raise_for_status().json()

        expiry = domain.day_after(main.now().date().isoformat(), 10)
        first = ask(f"Received 2 eggs from Ravi at ₹5 each, expiry {expiry}")
        corrected = ask("Received 3 eggs", first)
        assert corrected["kind"] == "guide" and "token" not in corrected
        review = ask("Paid in full", corrected)
        assert review["action"] == dict(
            type="receive", item="eggs", qty=3, cost=5, supplier="ravi", expiry=expiry, paid=15
        )
        updated = ask("Received 4 eggs", review)
        assert updated["action"] == dict(review["action"], qty=4, paid=20)
        assert client.get("/api/shop").json()["revision"] == 0
        assert client.post("/api/confirm", json={"token": review["token"]}).status_code == 409
        saved = (
            client.post("/api/confirm", json={"token": updated["token"]}).raise_for_status().json()
        )
        eggs = next(p for p in saved["products"] if p["id"] == "eggs")
        assert eggs["qty"] == 34 and any(b["expiry"] == expiry for b in eggs["batches"])


def test_different_supplier_or_sku_never_inherits_a_payment(catalog):
    original = dict(type="receive", item="eggs", supplier="ravi", qty=2, paid=4, due="2027-01-02")
    copy = deepcopy(original)
    result = receiving.turn(
        "Received 3 eggs from Ali", catalog.products, catalog.accounts, DAY, original
    )
    assert result == dict(type="receive", item="eggs", qty=3, supplier="Ali")
    other = receiving.turn("Received 3 milk", catalog.products, catalog.accounts, DAY, original)
    assert other["type"] == "clarify"
    assert original == copy


def test_explicit_amount_replaces_prior_full_payment(catalog):
    previous = dict(type="receive", item="eggs", supplier="ravi", qty=2, full=True, paid=10, cost=5)
    current = receiving.turn(
        "Received 3 eggs paid ₹4", catalog.products, catalog.accounts, DAY, previous
    )
    assert current == dict(type="receive", item="eggs", supplier="ravi", qty=3, paid=4, cost=5)


@pytest.mark.parametrize(
    "text,fields",
    [
        ("Received 2 eggs, expiry 10 days from now", dict(qty=10, expiry="2027-01-06")),
        ("Received 2 eggs, expiry 10 days from now", dict(qty=2, expiry="2027-01-09")),
        ("Received 2 eggs, expiry 10 days from now", dict(qty=2)),
        ("Received eggs, expiry 2027-01-06", dict(qty=6, expiry="2027-01-06")),
        ("Received eggs, due 2027-01-06", dict(qty=2027, due="2027-01-06")),
        ("Received eggs at ₹5 each, expiry 2027-01-06", dict(qty=5, expiry="2027-01-06")),
        ("Received eggs B2, expiry 2027-01-06", dict(qty=2, expiry="2027-01-06")),
        ("Received 2 eggs, due 2027-01-06", dict(qty=2, due="2027-01-05")),
        ("Received 2 eggs", dict(qty=2, expiry="2027-01-06")),
        ("Received 2 eggs, expiry 2027-01-06", dict(qty=2, due="2027-01-06")),
        ("Received 2 eggs, expiry 2027-01-06, paid 30", dict(qty=2, expiry="2027-01-06")),
        (
            "Received 2 eggs, due 2027-01-01, expiry 2027-01-06",
            dict(qty=2, expiry="2027-01-01", due="2027-01-06"),
        ),
        ("Received 2 eggs, expiry 2027-02-30", dict(qty=2, expiry="2027-02-30")),
    ],
)
def test_model_cannot_invent_dates_or_count_a_date_as_stock(catalog, text, fields):
    with pytest.raises(language._Unclear):
        language._validate(dict(type="receive", item="Eggs", **fields), catalog, text)


@pytest.mark.parametrize(
    "expiry", ["expiry 2027-01-06", "expires in 10 days", "expiry 10 days from now"]
)
def test_model_dates_and_amounts_are_verified_separately(catalog, expiry):
    text = f"Received 2 eggs from Ravi at ₹5 each, paid ₹3, due 2027-01-02, {expiry}"
    action = dict(
        type="receive",
        item="Eggs",
        qty=2,
        supplier="Ravi",
        cost=5,
        paid=3,
        due="2027-01-02",
        expiry="2027-01-06",
    )
    assert language._validate(dict(action), catalog, text) == dict(
        action, item="eggs", supplier="ravi"
    )


def test_short_supplier_change_cannot_move_an_old_payment(catalog):
    previous = dict(type="receive", item="eggs", supplier="ravi", qty=2, paid=4, due="2027-01-02")
    new = receiving.turn("From Ali", catalog.products, catalog.accounts, DAY, previous)
    assert new == dict(type="receive", item="eggs", supplier="Ali", qty=2)
    settled = receiving.turn("Paid in full", catalog.products, catalog.accounts, DAY, previous)
    assert settled["full"] and "due" not in settled and "paid" not in settled


@pytest.mark.parametrize("terms", ["paid 0", "unpaid", "paid nothing"])
def test_zero_payment_can_be_explicit_or_spoken(catalog, terms):
    text = f"Received 2 eggs from Ravi, {terms}, expiry 2027-01-06"
    action = dict(type="receive", item="Eggs", supplier="Ravi", qty=2, paid=0, expiry="2027-01-06")
    assert language._validate(dict(action), catalog, text)["paid"] == 0
    with pytest.raises(language._Unclear):
        language._validate(dict(action), catalog, "Received 2 eggs from Ravi, expiry 2027-01-06")


@pytest.mark.parametrize(
    "text,model,expected",
    [
        ("stock came today", {"expiry": "today"}, {}),
        ("stock came today", {"expiry": DAY}, {}),
        ("stock came today, expiry today", {"expiry": "today"}, {"expiry": DAY}),
        ("expiry 10 days from now", {"expiryDays": 10}, {"expiry": "2027-01-06"}),
        ("expiry 10 days from now", {"expiry": "10 days from now"}, {"expiry": "2027-01-06"}),
        ("expires in ten days", {"expiry": "2027-01-06"}, {"expiry": "2027-01-06"}),
        ("10 days expiry", {"expiryDays": 10}, {"expiry": "2027-01-06"}),
        ("കാലാവധി 10 ദിവസം", {"expiryDays": 10}, {"expiry": "2027-01-06"}),
        ("एक्सपायरी १० दिन", {"expiryDays": 10}, {"expiry": "2027-01-06"}),
        ("payment due in 10 days", {"due": "10 days"}, {"due": "2027-01-06"}),
        (
            "payment due 2027-01-01, expiry 2027-01-06",
            {"due": "2027-01-01", "expiry": "2027-01-06"},
            {"due": "2027-01-01", "expiry": "2027-01-06"},
        ),
        (
            "expiry in 10 days, balance due after 5 days",
            {"expiryDays": 10, "due": "2027-01-01"},
            {"expiry": "2027-01-06", "due": "2027-01-01"},
        ),
    ],
)
def test_online_date_roles_are_grounded_in_the_utterance(text, model, expected):
    from app.assistant import turn

    remaining = turn._validate_dates(model, language.normalize("Received 2 eggs, " + text), DAY)
    assert model == expected
    assert language.sarvam.numbers(remaining) == ["2"]


@pytest.mark.parametrize(
    "text,model",
    [
        ("payment due in 10 days", {"expiryDays": 10}),
        ("payment due in 10 days", {"expiry": "2027-01-06"}),
        ("expiry 10 days from now", {"expiry": "5 days from now"}),
        ("expiry 10 days from now", {"expiryDays": 3}),
        ("expiry 10 days from now", {"expiry": "2027-01-07"}),
        ("expiry 10 days ago", {"expiryDays": 10}),
        ("stock came 10 days ago", {"expiry": "10 days"}),
        ("expiry 0 days from now", {}),
        ("expiry 2 days, expiry 3 days", {}),
        ("expiry 2027-01-06, due 2027-01-01", {"due": "2027-01-06", "expiry": "2027-01-01"}),
        ("expiry 2027-01-06", {"due": "2027-01-06"}),
        ("stock arrived today", {"expiry": "2027-01-06"}),
        ("expiry 2027-02-30", {"expiry": "2027-02-30"}),
    ],
)
def test_online_disallows_untraceable_or_swapped_dates(text, model):
    from app.assistant import turn

    with pytest.raises(ValueError):
        turn._validate_dates(model, language.normalize(text), DAY)


def test_online_pack_followup_keeps_expiry_and_requires_real_quantity(catalog):
    from app.assistant import turn

    words = "Can you add eggs to the stock, like 2 extra packets in the eggs, and with expiry 10 days from now?"
    raw = dict(type="receive", item="Eggs", unit="pack", qty=2, expiry="10 days from now")
    pending = turn._receive(raw, catalog, words, DAY, None)
    assert pending["_pack"]["count"] == 2 and "qty" not in pending
    assert receiving.prepare(pending, catalog.products) == "packSize"
    assert turn._receive(dict(type="receive", perPack=6), catalog, "6 each", DAY, pending) == dict(
        type="receive", item="eggs", qty=12, expiry="2027-01-06"
    )
    with pytest.raises(ValueError):
        turn._receive(
            dict(raw, qty=10), catalog, "Received eggs, expiry 10 days from now", DAY, None
        )


@pytest.mark.parametrize(
    ("text", "raw", "expected"),
    [
        ("Add some ochre 250 ml", {"item": "Ochre paint 250ml"}, {"item": "ochre"}),
        ("4 tins of ochre 250 ml came", {"item": "Ochre paint 250ml", "qty": 4}, {"item": "ochre", "qty": 4}),
        ("250 ml ochre 3 tins received", {"item": "Ochre paint 250ml", "qty": 3}, {"item": "ochre", "qty": 3}),
        ("received 2 kg flour", {"item": "Flour", "qty": 2, "unit": "kg"}, {"item": "flour", "qty": 2}),
    ],
)
def test_a_pack_size_said_with_the_product_is_not_a_quantity(monkeypatch, text, raw, expected):
    from app.assistant import turn

    monkeypatch.setattr(language, "_today", lambda: date.fromisoformat(DAY))
    cat = language.Catalog(
        [
            dict(id="ochre", name="Ochre paint 250ml", unit="tin", aliases=["ochre"]),
            dict(id="flour", name="Flour", unit="kg", aliases=[]),
        ],
        [],
    )
    action = turn._receive({"type": "receive", **raw}, cat, text, DAY, None)
    assert action == {"type": "receive", **expected}


def test_a_different_pack_size_is_never_mapped_to_the_stocked_pack(monkeypatch):
    from app.assistant import turn

    monkeypatch.setattr(language, "_today", lambda: date.fromisoformat(DAY))
    cat = language.Catalog([dict(id="ochre", name="Ochre paint 250ml", unit="tin", aliases=["ochre"])], [])
    raw = {"type": "receive", "item": "Ochre paint 250ml", "qty": 1, "unit": "litre"}
    with pytest.raises(ValueError, match="stocks Ochre paint 250ml, not a 1l pack"):
        turn._receive(raw, cat, "add matt ochre 1 litre to stock", DAY, None)


@pytest.mark.parametrize(
    ("text", "raw", "expected"),
    [
        ("Add some ochre 250 ml", {"qty": 250, "unit": "ml"}, {"item": "ochre"}),
        ("Add some ochre 250 ml", {"qty": 250}, {"item": "ochre"}),
        ("Add some ochre", {"qty": 1, "unit": "tin"}, {"item": "ochre"}),
        ("250 tins of ochre 250 ml came", {"qty": 250}, {"item": "ochre", "qty": 250}),
    ],
)
def test_a_quantity_that_is_only_the_pack_size_is_asked_for(monkeypatch, text, raw, expected):
    from app.assistant import turn

    monkeypatch.setattr(language, "_today", lambda: date.fromisoformat(DAY))
    cat = language.Catalog([dict(id="ochre", name="Ochre paint 250ml", unit="tin", aliases=["ochre"])], [])
    action = turn._receive({"type": "receive", "item": "Ochre paint 250ml", **raw}, cat, text, DAY, None)
    assert action == {"type": "receive", **expected}
