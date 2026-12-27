"""Deterministic checks on untrusted proposals, separate from the paid HTTP replays."""

import pytest

from app.assistant import evidence, language, product_guide, turn


def catalogue(*names, unit="pack"):
    return language.Catalog(
        [
            {"name": name, "id": str(i), "unit": unit, "labels": [name]}
            for i, name in enumerate(names)
        ],
        [],
    )


@pytest.mark.parametrize(
    "text",
    [
        "Desert Flakes 250g",
        "Do we have 2 Desert Flakes 250g?",
        "2 Desert Flakes 250g cash UPI",
        "1 Desert Flakes 250g and 2 more",
        "2 Desert Flakes 250g for Kiran",
        "2 Desert Flakes 250g received",
        "2 Desert Flakes 250g at ₹80",
        "Don't sell 2 Desert Flakes 250g",
        "2 Desert Flakes",
        "2 Desert Flakes 500g",
    ],
)
def test_incomplete_or_ambiguous_line_is_not_an_anonymous_sale(text):
    cat = catalogue("Desert Flakes 250g", "Desert Flakes 750g")
    assert evidence.counter_line(text, cat) is None


def test_exact_pack_is_not_a_second_quantity():
    cat = catalogue("Desert Flakes 250g", "Desert Flakes 750g")
    assert evidence.counter_line("two Desert Flakes 250g UPI", cat) == {
        "type": "sale",
        "items": [{"item": "Desert Flakes 250g", "qty": 2}],
        "method": "upi",
    }


def test_inferred_opening_stock_stays_blank():
    name = "Aspen Fibre 400g"
    fields = evidence.new_fields(
        dict(type="product", name=name, qty=1, price=78, unit="piece"),
        f"introduce {name} for 78 rupees",
    )
    assert fields == dict(type="product", name=name, price=78)
    fields.pop("type")
    reply = product_guide._reply(fields, "en-IN")
    assert name in reply["lines"][0] and reply["field"] == "qty"


def test_invented_price_or_wrong_pack_is_not_accepted():
    with pytest.raises(ValueError):
        evidence.new_fields(dict(name="Plain Floss", price=98), "Plain Floss at 89")
    with pytest.raises(ValueError):
        evidence.new_fields(dict(name="Plain Floss 20g"), "Please add Plain Floss 30g")


def test_correction_only_replaces_a_complete_line():
    cat = catalogue("Maple", "Flax")
    assert evidence.corrected("2 Maple sorry I meant 3 Flax", cat) == "3 Flax"
    original = "2 Maple on credit sorry I meant 3 Flax"
    assert evidence.corrected(original, cat) == original


def test_multiplier_requires_a_real_pack_and_preserves_the_other_numeric_fields():
    cat = catalogue("Quartz", unit="piece")
    proposal = dict(type="receive", item="Quartz", qty=3, unit="crates", perPack=16)
    action = turn._receive(proposal, cat, "3 crates of Quartz, 16 each", "2026-12-27", None)
    assert action == dict(type="receive", item="0", qty=48)
    with pytest.raises(ValueError):
        turn._receive(proposal, cat, "3 Quartz at 16 each", "2026-12-27", None)
    with pytest.raises(ValueError):
        turn._receive(proposal, cat, "3 crates of Quartz, 18 each", "2026-12-27", None)


def test_swapped_counts_fail_even_when_the_total_and_number_set_match():
    cat = catalogue("Vermilion", "Amber")
    text = "Bill 13 Amber and 4 Vermilion"
    rows = [{"item": "Vermilion", "qty": 4}, {"item": "Amber", "qty": 13}]
    evidence.check_assignments(text, rows, cat)
    rows[0]["qty"], rows[1]["qty"] = rows[1]["qty"], rows[0]["qty"]
    with pytest.raises(ValueError, match="quantity belongs"):
        evidence.check_assignments(text, rows, cat)


def test_report_unit_must_match_product_and_pack():
    cat = catalogue("Nut Flakes", "Flour 100g", "Flour 500g")
    assert evidence.resolve_unit_label("Nut Flakes packets", cat) == "Nut Flakes"
    for label in ("Nut Flakes bottles", "Flour packets", "Flour 200g", "Fine Nut Flakes"):
        assert evidence.resolve_unit_label(label, cat) == label


def test_single_word_identity_evidence_cannot_introduce_a_catalogue_size():
    names = ["Milled cereal 500g"]
    assert evidence._quoted_word("2 अनाज", names) == "अनाज"
    assert evidence._quoted_word("അരി മൂന്ന്", names) == "അരി"
    for text in ("अनाज", "500g 2", "2 500", "2 मोटा अनाज", "2 अनाज 500g"):
        assert evidence._quoted_word(text, names) is None


def test_translated_generic_label_cannot_choose_between_pack_sizes():
    cat = catalogue("Milled cereal 500g", "Milled cereal 250g")
    raw = {"type": "sale", "items": [{"item": "Milled cereal 500g", "qty": 2}]}
    with pytest.raises(ValueError, match="Which pack size"):
        evidence.bind("2 अनाज", raw, cat, cat.products, None, None, verified=True)


@pytest.mark.parametrize(
    ("added", "shared", "exact"),
    [
        ("Quartz drink 1L", {"drink"}, {"umber drink", "पेय"}),
        ("Lark umber drink 1L", {"drink", "umber drink", "पेय"}, set()),
        ("Drink straws", set(), {"drink", "umber drink", "पेय"}),
        ("Umber drink 12 pcs", {"drink", "umber drink", "पेय"}, set()),
    ],
)
def test_sample_search_words_cover_the_shops_own_products_of_that_kind(added, shared, exact):
    sample = dict(id="s", name="Umber drink 500ml", unit="bottle", labels=["पेय", "umber drink", "drink"])
    cat = language.Catalog([sample, dict(id="own", name=added, unit="bottle")], [])
    for label in shared:
        with pytest.raises(language._Unclear):
            cat.item(label)
    assert {label for label in exact if cat.item(label) == "s"} == exact
    assert cat.item("Umber drink 500ml") == "s" and cat.item(added) == "own"
