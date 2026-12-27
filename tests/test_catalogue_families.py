"""Variant projections rank only the current shop's original, authorized rows."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.assistant import catalogue_index, encoder, retrieval


def catalogue():
    return [
        dict(id=str(i), name=f"Maker{brand} series{family} {size}ml", aliases=[])
        for i, (brand, family, size) in enumerate(
            (b, f, s) for b in range(3) for f in range(12) for s in (250, 550)
        )
    ]


def rows(products):
    return tuple((p["name"], tuple(p["aliases"]), tuple(p.get("labels", ()))) for p in products)


def test_family_reduction_is_ranking_only():
    products = catalogue()
    names, groups, labels = catalogue_index._projection("owner", rows(products))
    assert len(names) == 12
    assert sorted(i for group in groups for i in group) == list(range(len(products)))
    assert len({names[i] for i in range(len(groups))}) == len(groups)
    ids = catalogue_index._fuse(
        "any suggestions", products, groups, list(range(len(groups))), {}, {}, {}, [], 32
    )
    assert len(set(ids)) == len(ids) == 32
    assert len({products[i]["name"].split()[1] for i in ids[:12]}) == 12
    assert [products[i]["name"] for i in ids] == [
        labels[i][0].replace("maker", "Maker") for i in ids
    ]


def test_unique_names_retain_full_embedding_text():
    p = [dict(name=f"Unique{x} {x} ml", aliases=[]) for x in range(50)]
    names, groups, _ = catalogue_index._projection("owner", rows(p))
    assert [n.strip() for n in names] == [x["name"] for x in p]
    assert len(groups) == len(p)


@pytest.fixture
def vector_cache(tmp_path, monkeypatch):
    if not (encoder.ROOT / "model_quantized.onnx").is_file():
        pytest.skip("Install the local encoder to run vector tests")
    monkeypatch.setenv("TINKILI_VECTOR_DIR", str(tmp_path / "index"))
    return tmp_path / "index"


def test_authorized_snapshot_does_not_reuse_skus_or_aliases(vector_cache):
    products = catalogue()
    products[-1].update(aliases=["மின்விளக்கு"], labels=["गुलाब जल"])
    query = "मुझे दो गुलाब जल चाहिए"
    assert retrieval.shortlist(query, products, owner="a")[0] is products[-1]
    assert retrieval.shortlist("மின்விளக்கு", products, owner="a")[0] is products[-1]
    assert len(list(vector_cache.glob("*.sqlite"))) == 1
    products[-1]["id"] = "new_id"
    products[-1]["labels"] = []
    products[0]["labels"] = ["गुलाब जल"]
    assert retrieval.shortlist(query, products, owner="a")[0] is products[0]
    assert retrieval.shortlist("மின்விளக்கு", products, owner="b")[0]["id"] == "new_id"
    assert len(list(vector_cache.glob("*.sqlite"))) == 2
    products.reverse()
    assert retrieval.shortlist(query, products, owner="b")[0] is products[-1]
    assert all(
        p["id"] != "new_id" for p in retrieval.shortlist("மின்விளக்கு", products[1:], owner="b")
    )


def test_concurrent_builds_preserve_full_literal_variants(vector_cache):
    products = catalogue()

    def ask(i):
        result = retrieval.shortlist(f"3 {products[i]['name']}", products, owner="scope")
        assert len(result) == 32 and all(
            any(p is original for original in products) for p in result
        )
        assert result[0] is products[i]

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(ask, [0, 22, 40, 66, 31, 27, 15, 8]))
    assert len(list(vector_cache.glob("*.sqlite"))) == 1
