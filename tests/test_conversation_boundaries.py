"""Direct safety probes with invented catalogue data and explicit model proposals."""

import pytest

from app.assistant import evidence, language, turn, variants
from app.reports import grounding


def catalogue(*pairs):
    return language.Catalog(
        [dict(id=str(i), name=name, unit=unit, aliases=[]) for i, (name, unit) in enumerate(pairs)],
        [],
    )


@pytest.mark.parametrize(
    "text",
    [
        "4 packs of Cobalt and 9 jars of Ochre",
        "Cobalt 4 Ochre 9",
        "4 Cobalt 9 Ochre",
    ],
)
def test_quantity_assignment_is_independent_of_model_row_order(text):
    cat = catalogue(("Ochre", "jar"), ("Cobalt", "pack"))

    def lines(a, b):
        return [dict(item="Ochre", qty=a), dict(item="Cobalt", qty=b)]

    evidence.check_assignments(text, lines(9, 4), cat)
    with pytest.raises(ValueError):
        evidence.check_assignments(text, lines(4, 9), cat)


def test_measures_respect_selling_unit_and_ambiguity():
    text = "a pair of Blades"
    for cat in (
        catalogue(("Blades", "pair")),
        catalogue(("Blades 4g", "piece"), ("Blades 8g", "piece")),
    ):
        assert evidence.expand_measures(text, cat) == text
    cat = catalogue(("Blades", "piece"))
    assert evidence.expand_measures(text, cat) == "2 Blades"
    assert evidence.expand_measures("two dozen of Blades", cat) == "24 Blades"


def test_token_split_never_fuses_two_real_product_names():
    text = "rose bud 3"
    cat = catalogue(("Rosebud", "bunch"))
    variants.extend(cat, text)
    assert evidence.counter_line(text, cat)["items"] == [dict(item="Rosebud", qty=3)]
    cat = catalogue(("Rosebud", "bunch"), ("Rose", "piece"), ("Bud", "piece"))
    variants.extend(cat, text)
    assert evidence.counter_line(text, cat) is None


def test_dynamic_selling_unit_and_multiple_sizes():
    cat = catalogue(("Alabaster 44mg strip", "strip"))
    variants.extend(cat, "3 alabaster strips")
    assert evidence.counter_line("3 Alabaster strips", cat)["items"][0]["qty"] == 3
    cat = catalogue(("Alabaster 44mg strip", "strip"), ("Alabaster 66mg strip", "strip"))
    variants.extend(cat, "3 alabaster strips")
    assert evidence.counter_line("3 Alabaster strips", cat) is None


def test_ledger_roles_cannot_swap_even_if_arithmetic_matches():
    cat = catalogue(("Wool", "pack"))
    text = "Received 6 packs of Wool at 45 rupees per pack"

    def receive(qty, cost):
        return turn._receive(
            dict(type="receive", item="Wool", unit="pack", qty=qty, cost=cost),
            cat,
            text,
            "2026-10-01",
            None,
        )

    assert receive(6, 45)["qty"] == 6
    with pytest.raises(ValueError):
        receive(45, 6)
    text = "Add new Cashmere, 5 in stock at 120 each"

    def create(qty, price):
        return evidence.new_fields(
            dict(type="product", name="Cashmere", qty=qty, price=price), text
        )

    assert create(5, 120)["qty"] == 5
    with pytest.raises(ValueError):
        create(120, 5)


def test_unresolved_debtor_cannot_create_credit_by_pronoun():
    cat = catalogue(("Satin", "piece"))
    proposed = dict(type="sale", items=[dict(item="Satin", qty=3)], customer="they", paid=18)
    with pytest.raises(ValueError):
        turn._sale_terms(proposed, "They took 3 Satin and paid 18", cat)


def test_named_product_wins_over_previous_sku_and_period_is_current():
    shop = {"products": {"a": {"id": "a", "name": "Sky"}, "b": {"id": "b", "name": "Ocean"}}}
    ctx = {"kind": "units", "item": "a", "period": "last_week"}
    result = grounding.ground(
        dict(type="query", topic="stock", item="b", period="last_week"),
        "Is that Ocean in stock?",
        shop,
        ctx,
    )
    assert result["item"] == "b" and result["period"] == "day"
    with pytest.raises(ValueError):
        grounding.ground(
            dict(type="query", topic="stock", item="b", period="last_week"),
            "Ocean stock last week",
            shop,
            ctx,
        )


def test_splitting_an_alias_must_not_create_phantom_items():
    products = [dict(id="r", name="Ruby", unit="gram", aliases=["round"])]
    cat = language.Catalog(products, [])
    variants.extend(cat, "ro und 5")
    assert cat.item("ro und") is None


def test_review_uses_explicit_pairs_only_when_every_value_agrees():
    cat = catalogue(("Graphite", "pack"), ("Tinsel", "piece"))
    rows = [dict(item="Graphite", qty=4), dict(item="Tinsel", qty=3)]
    assert evidence.source_order("4 Tinsel and 3 packs of Graphite", rows, cat) == [
        dict(item="Tinsel", qty=4),
        dict(item="Graphite", qty=3),
    ]
    assert evidence.source_order("4 Tinsel and 3 Graphite with 25 paid", rows, cat) == rows
    assert evidence.source_order("4 Tinsel and 5 Graphite", rows, cat) == rows


def test_unspoken_calendar_period_cannot_be_taught():
    from app.assistant.routing import _corroborated

    assert not _corroborated("My revenue", dict(topic="revenue", period="last_month"))
    assert grounding.reusable("My revenue last month", dict(topic="revenue", period="last_month"))


def test_tender_cannot_become_a_customer_or_create_credit():
    cat = catalogue(("Graphite", "piece"))
    raw = dict(type="sale", items=[dict(item="Graphite", qty=4)], customer="UPI", method="upi")
    turn._sale_terms(raw, "4 Graphite, paid via UPI", cat)
    assert "customer" not in raw and raw["method"] == "upi"
    with pytest.raises(ValueError):
        turn._sale_terms(dict(raw, customer="Customer", paid=0), "Customer took 4 Graphite", cat)


def test_buyer_adjudication_needs_one_complete_item_and_a_single_bound_amount():
    from app.orders.semantic_basket import _literal_binding

    cat = catalogue(("Orchard Quince", "box"))
    for text in (
        "1 and 2 orchard quince",
        "3 green orchard quince",
        "orchard quince",
        "-3 orchard quince",
    ):
        assert _literal_binding(text, {"0"}, cat, cat.products) is None
    binding = _literal_binding("wrap 4 of the orchard quince", {"0"}, cat, cat.products)
    assert binding.qty == 4 and binding.fingerprint == "" and binding.item == "0"


@pytest.mark.parametrize(
    "code,word",
    list(
        zip(
            "en hi ml ta bn gu kn te mr pa od".split(),
            "two दो രണ്ട് இரண்டு দুই બે ಎರಡು రెండు दोन ਦੋ ଦୁଇ".split(),
            strict=True,
        )
    ),
)
def test_spelled_quantity_across_speech_locales(code, word):
    from app.assistant import sarvam

    assert code in sarvam.DIRECT
    cat = catalogue(("Linen", "piece"))
    assert evidence.counter_line(f"{word} Linen", cat) == {
        "type": "sale",
        "items": [{"item": "Linen", "qty": 2}],
    }


@pytest.mark.parametrize("text", ["3 Linen mat becho", "3 Linen விற்க வேண்டாம்", "3 Linen വിൽക്കരുത്"])
def test_negation_is_never_a_counter_line(text):
    assert evidence.NEGATION.search(text.lower())
    assert evidence.counter_line(text, catalogue(("Linen", "piece"))) is None


def test_catalogue_suggestions_do_not_include_unrelated_units():
    products = [
        dict(name="Winter Willow", unit="sachet", id="a"),
        dict(name="Mosaic", unit="tub", id="b"),
        dict(name="Cyan", unit="sachet", id="c"),
    ]
    cat = language.Catalog(products, [])
    with pytest.raises(ValueError) as exc:
        evidence.bind(
            "2 unlabelled sachets", dict(item="Cyan"), cat, products, None, None, verified=True
        )
    assert "Cyan" in str(exc.value) and "Winter Willow" in str(exc.value)
    assert "Mosaic" not in str(exc.value)
