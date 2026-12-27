"""Hybrid shortlist: typo-tolerant words, incremental embeddings, sizes and scope isolation."""

import sqlite3

import pytest

from app.assistant import catalogue_index, encoder, lexical, retrieval, sizes


def test_typo_and_prefix_words_come_only_from_catalogue_labels():
    words = lexical.Lexicon([("detergent powder 1kg",), ("tomato 1kg",), ("toothpaste 150g",)])
    assert set(words.expand("detregent")) == {"detergent"}
    assert set(words.expand("tomatos")) == {"tomato"}
    assert words.expand("tooth") == {"toothpaste": 0.7}
    assert words.expand("zzqx") == {}
    scores, matched = words.score("tomoto")
    assert set(scores) == {1} and matched > 0


def test_tokens_split_sizes_and_keep_indic_marks():
    assert lexical.tokens("Oil 1L, (pure)") == ["Oil", "1", "L", "pure"]
    assert lexical.tokens("തക്കാളി 1kg") == ["തക്കാളി", "1", "kg"]


def test_distance_is_bounded():
    assert lexical.distance("tomato", "tomoto", 2) == 1
    assert lexical.distance("abc", "abcdefgh", 2) == 3


def test_size_compatibility_is_unit_arithmetic_only():
    assert sizes.sizes("1 litre oil") == {("volume", 1000)}
    assert sizes.sizes("half kg") == set()
    assert sizes.sizes("1/2 kg sugar") == {("mass", 500)}
    assert sizes.compatibility("1 litre oil", "Sunflower oil 1000ml") == 1
    assert sizes.compatibility("1 litre oil", "Sunflower oil 5L") == 0
    assert sizes.compatibility("oil", "Sunflower oil 5L") == 1


@pytest.fixture
def vector_dir(tmp_path, monkeypatch):
    if not (encoder.ROOT / "model_quantized.onnx").is_file():
        pytest.skip("Install the local encoder to run vector tests")
    monkeypatch.setenv("TINKILI_VECTOR_DIR", str(tmp_path / "v"))
    catalogue_index._MATRICES.clear()
    return tmp_path / "v"


def rows(n):
    return [{"id": f"p{i}", "name": f"Item{i} widget {i % 7}00g"} for i in range(n)]


def test_catalogue_edit_embeds_only_changed_labels(vector_dir, monkeypatch):
    products = rows(300)
    calls = []
    real = encoder.embed_batch

    def counting(texts):
        calls.append(len(texts))
        return real(texts)

    monkeypatch.setattr(encoder, "embed_batch", counting)
    retrieval.shortlist("something", products, owner="shop")
    first = sum(calls)
    assert first > 300 - 10
    calls.clear()
    catalogue_index._MATRICES.clear()
    products[5]["name"] = "Brand new lantern"
    retrieval.shortlist("something", products, owner="shop")
    # One changed label plus the query.
    assert sum(calls) <= 3
    files = list(vector_dir.glob("*.sqlite"))
    assert len(files) == 1


def test_store_is_scoped_and_bounded(vector_dir):
    retrieval.shortlist("x", rows(40), owner="a")
    retrieval.shortlist("x", rows(40), owner="b")
    assert len(list(vector_dir.glob("*.sqlite"))) == 2
    for round_ in range(12):
        catalogue_index._MATRICES.clear()
        changed = [{"id": f"q{i}", "name": f"Gadget{round_}x{i}"} for i in range(80)]
        retrieval.shortlist("x", changed, owner="a")
    biggest = max(
        sqlite3.connect(f).execute("SELECT count(*) FROM embeddings").fetchone()[0]
        for f in vector_dir.glob("*.sqlite")
    )
    assert biggest <= 2 * 80 + 512 + 80


def test_results_never_leave_the_supplied_rows(vector_dir):
    shop_a = [{"id": "a1", "name": "Coconut oil 1L"}, {"id": "a2", "name": "Rice 5kg"}]
    shop_b = [{"id": "b1", "name": "Notebook"}, {"id": "b2", "name": "Ball pen"}]
    assert {p["id"] for p in retrieval.shortlist("coconut oil", shop_a, owner="a")} <= {"a1", "a2"}
    assert {p["id"] for p in retrieval.shortlist("coconut oil", shop_b, owner="b")} <= {"b1", "b2"}


def test_misspelt_request_ranks_the_intended_row_first(vector_dir):
    products = [{"id": str(i), "name": f"Brand{i} tile grout {i}kg"} for i in range(60)]
    products.append({"id": "t", "name": "Detergent powder 1kg"})
    assert retrieval.shortlist("detregent powdr", products, owner="o")[0]["id"] == "t"


def test_stated_size_prefers_the_matching_pack(vector_dir):
    products = [
        {"id": "s1", "name": "Sunflower oil 500ml"},
        {"id": "s2", "name": "Sunflower oil 1L"},
        {"id": "s3", "name": "Sunflower oil 5L"},
        *({"id": f"f{i}", "name": f"Filler{i} brush"} for i in range(40)),
    ]
    assert retrieval.shortlist("2 bottles of 1 litre sunflower", products, owner="o")[0]["id"] == "s2"
