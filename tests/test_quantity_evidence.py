import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant import evidence, language, planner, variants
from app.shop import domain


@pytest.mark.parametrize(
    "value", ["1e9", "-4", "NaN", "infinity", "", None, "1/2", "1.2.3", "9" * 200]
)
def test_generated_amount_must_be_a_bounded_decimal(value):
    with pytest.raises(ValueError):
        language.parse_amount(value)


def test_fractional_writeoff_and_restore(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "loss.sqlite"))
    with TestClient(main.app) as client:

        def shop():
            return client.get("/api/shop").raise_for_status().json()

        def qty():
            return next(p["qty"] for p in shop()["products"] if p["id"] == "rice")

        initial = qty()
        for action, expected in [
            (dict(type="writeoff", item="rice", qty=0.125), initial - 0.125),
            (dict(type="undo"), initial),
        ]:
            before = shop()
            review = (
                client.post("/api/plan", json=dict(action=action, revision=before["revision"]))
                .raise_for_status()
                .json()
            )
            assert shop()["revision"] == before["revision"]
            for _ in range(2):
                client.post("/api/confirm", json=dict(token=review["token"])).raise_for_status()
                assert qty() == expected
                assert shop()["reports"]["day"]["revenue"] == 0
                assert shop()["revision"] == before["revision"] + 1
    assert domain.line_value(125, 0.1) == 13


@pytest.mark.parametrize(
    "unit,qty", [("pack", 0.2), ("kg", 0.0011), ("box", -1), ("kg", float("nan")), ("kg", True)]
)
def test_unsupported_precision_is_never_silently_rounded(unit, qty):
    with pytest.raises(domain.RuleError):
        domain.quantity(qty, unit)


def test_conflicting_sizes_require_a_selection():
    products = [dict(id=str(n), name=f"Sun Pear {n}g", unit="box") for n in (175, 250)]
    cat = language.Catalog(products, [])
    variants.extend(cat, "3 sun pears")
    with pytest.raises(language._Unclear):
        cat.item("sun pears")
    assert cat.item("sun pear 175g") == "175"
    with pytest.raises(ValueError):
        evidence.verify_measures("3kg", [(products[0], 3)])


def test_wrong_account_transfer_response_is_rejected(monkeypatch):
    monkeypatch.setattr(planner, "_call", lambda *a: {"event": "unrecognized", "method": "cash"})
    with pytest.raises(planner.InvalidPlan):
        planner.ledger_move("Named person paid", "customer", "unused", None)


@pytest.mark.parametrize("kind", ["receive", "sale", "writeoff", "query"])
@pytest.mark.parametrize("verifier", ["refuses", "quotes"])
def test_model_agreement_cannot_substitute_a_different_product(kind, verifier, monkeypatch):
    from app.assistant import aliases

    products = [dict(id="xy", name="Stone Millet", unit="kg")]
    cat = language.Catalog(products, [])
    raw = {"type": kind, "item": "Stone Millet"}
    if kind == "sale":
        raw = {"type": kind, "items": [dict(item="Stone Millet", qty=5)]}

    def verify(*args):
        if verifier == "refuses":
            raise ValueError("no span")
        return ["Stone Rye"]

    monkeypatch.setattr(evidence, "verify_match", verify)
    if verifier == "refuses":
        with pytest.raises(ValueError, match="catalogue"):
            evidence.bind("5 kg of Stone Rye", raw, cat, products, "unused", None, verified=True)
    else:
        # Agreement between model passes only produces a question for the merchant.
        with pytest.raises(aliases.ProductChoice) as asked:
            evidence.bind("5 kg of Stone Rye", raw, cat, products, "unused", None, verified=True)
        assert asked.value.phrase == "Stone Rye" and asked.value.options == ["xy"]
    assert not cat.item("Stone Rye")


def test_corrected_count_alone_cannot_overwrite_inventory():
    cat = language.Catalog([dict(id="x", name="Lanterns", unit="piece")], [])
    text = evidence.corrected("two lanterns... no wait three lanterns")
    assert text == "three lanterns"
    with pytest.raises(ValueError):
        evidence.require_stock_instruction(text, cat)
    evidence.require_stock_instruction("I counted three lanterns in stock", cat)


def test_write_off_clears_expired_batches_before_fresh_stock():
    from app.shop.transactions import execute

    s = domain.start(True, "2026-12-27")
    milk = s["products"]["milk"]
    fresh = sum(b["qty"] for b in milk["batches"] if not b["expiry"] or b["expiry"] >= "2026-12-27")
    milk["batches"].append(dict(qty=2, expiry="2026-12-26", cost=2000))
    title, lines = execute(s, dict(type="writeoff", item="milk", qty=2), "2026-12-27", True)
    assert "2 expired 2026-12-26" in lines
    left = s["products"]["milk"]["batches"]
    assert not any(b["expiry"] and b["expiry"] < "2026-12-27" for b in left)
    assert sum(b["qty"] for b in left) == fresh
    # A larger write-off takes the remainder from sellable stock and says so.
    s["products"]["milk"]["batches"].append(dict(qty=1, expiry="2026-12-25", cost=2000))
    _, lines = execute(s, dict(type="writeoff", item="milk", qty=2), "2026-12-27", True)
    assert "1 expired 2026-12-25" in lines
    assert sum(b["qty"] for b in s["products"]["milk"]["batches"]) == fresh - 1


def test_receiving_asks_for_cost_when_the_catalogue_cost_is_unknown():
    from app.assistant import receiving

    unknown = [{"id": "jam", "unit": "jar", "cost": 0, "costKnown": False}]
    known = [{"id": "jam", "unit": "jar", "cost": 40, "costKnown": True}]
    action = {"item": "jam", "qty": 3, "supplier": "Ravi", "paid": 0}
    assert receiving.prepare(dict(action), unknown) == "cost"
    assert receiving.prepare(dict(action, cost=35), unknown) is None
    assert receiving.prepare(dict(action), known) is None
    assert receiving.prepare({"item": "jam", "qty": 3}, unknown) is None


@pytest.mark.parametrize(
    "text, action",
    [
        ("received 28 milk 2", dict(type="receive", item="milk", qty=2, cost=28)),
        ("milk 28 2", dict(type="sale", items=[dict(item="milk", qty=28)], paid=2)),
    ],
)
def test_two_bare_numbers_that_could_swap_roles_are_asked_about(text, action):
    with pytest.raises(ValueError, match="Which number is the quantity"):
        evidence.check_money_roles(text, action)


@pytest.mark.parametrize(
    "text, action",
    [
        ("received 28 milk at 2", dict(type="receive", item="milk", qty=28, cost=2)),
        ("received 28 milk ₹2 each", dict(type="receive", item="milk", qty=28, cost=2)),
        ("sold 2 milk for 56", dict(type="sale", items=[dict(item="milk", qty=2)], paid=56)),
        ("received 5 milk 5 rupees", dict(type="receive", item="milk", qty=5, cost=5)),
    ],
)
def test_labelled_or_equal_numbers_are_not_questioned(text, action):
    evidence.check_money_roles(text, action)
