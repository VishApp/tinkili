"""Retrieval returns current authorized rows. Recognition never grants write access."""

import random
import string
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from app.assistant import catalogue_index, encoder, retrieval


def products(n):
    rng = random.Random(6481)
    rows = [
        {"id": str(i), "name": "".join(rng.choices(string.ascii_lowercase, k=12))} for i in range(n)
    ]
    rows[-1].update(name="Winter cap", aliases=["Ski hat"], labels=["തൊപ്പി"])
    return rows


def test_literal_shortlist_does_not_build_large_vector_index(tmp_path, monkeypatch):
    folder = tmp_path / "cache"
    monkeypatch.setenv("TINKILI_VECTOR_DIR", str(folder))
    rows = products(450)
    for phrase in ["winter CAP", "Ski hat", "തൊപ്പി"]:
        hit = retrieval.shortlist(f"2 {phrase}", rows)
        assert hit == [rows[-1]]
    rows[2]["aliases"] = ["Ski hat"]
    assert {p["id"] for p in retrieval.shortlist("Ski hat", rows)} == {"2", "449"}
    rows.pop()
    assert retrieval.shortlist("Ski hat", rows) == [rows[2]]
    assert not folder.exists()


@pytest.mark.parametrize("text", ["2 winter cap 4 gloves", "2 winter cap and two gloves", "3"])
def test_an_unmatched_number_or_numeric_alias_alone_does_not_narrow_a_basket(text):
    assert not catalogue_index._complete_match(text, [("winter cap", "3")], [0])


def test_repeated_units_and_two_explicit_items_can_use_literal_ranking():
    assert catalogue_index._complete_match(
        "2 Jute 150g and 4 Reeds", [("jute 150g",), ("reeds",)], [0, 1]
    )


def test_diversity_preserves_closest_head_and_avoids_duplicate_tail():
    unit = np.eye(7, dtype="<f4")
    rows = [(i, 0.3, unit[0].tobytes()) for i in range(18)]
    rows.extend((18 + i, 0.4, v.tobytes()) for i, v in enumerate(unit[1:]))
    chosen = catalogue_index._diverse(rows, 8)
    assert chosen[:5] == list(range(5))
    assert len(chosen) == len(set(chosen)) == 8
    assert min(chosen[5:]) >= 18


@pytest.mark.skipif(
    not (encoder.ROOT / "model_quantized.onnx").exists(), reason="requires installed ONNX encoder"
)
def test_cold_concurrent_semantic_search_maps_sorted_batches_to_real_rows(tmp_path, monkeypatch):
    folder = tmp_path / "cache"
    monkeypatch.setenv("TINKILI_VECTOR_DIR", str(folder))
    rows = products(320)
    rows[141]["name"] = "Protective insulated waterproof mittens"
    vector = encoder.embed(rows[141]["name"])
    with ThreadPoolExecutor(max_workers=3) as pool:
        sets = list(pool.map(lambda _: retrieval.shortlist("", rows, vector), range(3)))
    assert all(hits[0] is rows[141] and len(hits) == 32 for hits in sets)
    assert len(list(folder.glob("*.sqlite"))) == 1
    assert [p["id"] for p in sets[0]] == [p["id"] for p in sets[1]]


def test_empty_catalogue_needs_no_encoder_or_vector_index():
    assert retrieval.shortlist("unused", []) == []
