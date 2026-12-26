"""Real local embeddings and vector search. Scripted proposals exercise the untrusted model boundary."""

import json
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant import encoder, language, planner, retrieval, turn
from app.platform.auth import Principal
from app.shop.domain import start, view

DAY = "2026-12-27"
PACK = "Can you add eggs to the stock, like 2 extra packets in the eggs, and with expiry 10 days from now?"
MODEL = pytest.mark.skipif(
    not (encoder.ROOT / "model_quantized.onnx").exists(),
    reason="Run python app/assistant/encoder.py for encoder tests",
)


def catalogue():
    return language.Catalog(view(start(True, DAY), DAY)["products"], [])


@pytest.mark.parametrize(
    "change",
    [
        {"qty": 10},
        {"qty": 12},
        {"expiryDays": 4},
        {"expiry": "2030-01-01"},
        {"item": "Bread"},
        {"shelf": "A2"},
        {"paid": 4},
        {"cost": 99},
        {"full": True},
        {"perPack": 10},
        {"perPack": 6},
        {"qty": -2},
    ],
)
def test_unsupported_receipt_evidence_rejected(change):
    proposal = dict(type="receive", item="Eggs", qty=2, unit="pack", expiryDays=10)
    with pytest.raises((ValueError, language._Unclear)):
        turn._receive({**proposal, **change}, catalogue(), PACK, DAY, None)


def test_unit_omission_does_not_drop_pack_or_expiry():
    proposal = dict(type="receive", item="Eggs", qty=2, expiryDays=10)
    result = turn._receive(proposal, catalogue(), PACK, DAY, None)
    assert result["_pack"] == {"unit": "packet", "count": 2}
    assert "qty" not in result
    assert turn._pack_count(result, 6) == dict(
        type="receive", item="eggs", qty=12, expiry="2027-01-06"
    )


def test_preserve_supplier_terms_on_same_sku_and_block_other_sku():
    terms = dict(
        type="receive", item="eggs", cost=6, paid=5, supplier="supplier", expiry="2027-01-06", qty=2
    )
    result = turn._receive(
        dict(type="receive", item="Eggs", qty=3), catalogue(), "Received 3 eggs", DAY, terms
    )
    assert result == {**terms, "qty": 3}
    with pytest.raises(ValueError):
        turn._receive(
            dict(type="receive", item="Bread", qty=3), catalogue(), "Received 3 bread", DAY, terms
        )


@MODEL
def test_vector_search_recovers_a_product_outside_lexical_cutoff():
    products = [dict(id=str(j), name=f"Notebook {j}", unit="piece") for j in range(40)]
    products.append(dict(id="green", name="Vegetables", unit="kg"))
    ranked = retrieval.shortlist("fresh produce", products)
    assert 1 <= len(ranked) <= 32
    assert "green" in [p["id"] for p in ranked]
    assert not any(p["id"] == "green" for p in retrieval.shortlist("fresh produce", products[:-1]))


@MODEL
def test_real_encoder_centroids_conflict_expiration_and_scope():
    u = Principal("u1", "s1", True, "judge", "local")
    scopes = {
        retrieval.scope(actor, "test")
        for actor in (u, replace(u, role="shopper"), replace(u, shop_id="s2"), replace(u, uid="u2"))
    }
    assert len(scopes) == 4
    state = {"undo": {}}
    owner = retrieval.scope(u, "test")
    v = encoder.embed("We received three boxes of fresh tea")
    q = encoder.embed("The new tea delivery has arrived")
    retrieval.train(state, retrieval.sample(owner, v, "receive"), time.time())
    model = state["intentModels"][owner]
    prediction = retrieval.predict(model, q)
    assert prediction and prediction["intent"] == "receive"
    assert retrieval.predict(model, encoder.embed("Customers owe me money")) is None
    retrieval.train(state, retrieval.sample(owner, v, "buy"), time.time())
    assert retrieval.predict(state["intentModels"][owner], q) is None
    model["examples"][0]["until"] = 1
    assert retrieval.predict(model, q) is None


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "qa.db"))
    monkeypatch.setenv("TINKILI_INTERPRETER", "semantic")
    monkeypatch.setenv("SARVAM_API_KEY", "test-contract")
    with TestClient(main.app) as c:
        yield c


@MODEL
def test_confirm_replay_undo_shop_isolation_and_new_wording(api, monkeypatch):
    payloads = []

    def extract(data, *args):
        payloads.append(data)
        return dict(type="receive", item="Bread", qty=2)

    monkeypatch.setattr(planner, "extract", extract)
    shop = api.get("/api/shop").json()

    def state():
        return main.app.state.db.transact(shop["shopId"], lambda s: (s, s))

    def ask(text, rev=0):
        return api.post("/api/plan", json={"text": text, "revision": rev}).raise_for_status().json()

    p = ask("Received 2 bread")
    assert p["kind"] == "review" and "intentModels" not in state()
    assert "accounts" not in json.dumps(payloads[0]["history"])
    for _ in range(2):
        api.post("/api/confirm", json={"token": p["token"]}).raise_for_status()
    saved = state()
    assert saved["revision"] == 1
    assert next(iter(saved["intentModels"].values()))["generation"] == 1
    assert "Received 2 bread" not in json.dumps(saved)
    assert "intentModels" not in api.get("/api/shop").json()
    other = api.get("/api/shop", headers={"x-tinkili-catalogue": "green"}).json()
    assert "intentModels" not in main.app.state.db.transact(other["shopId"], lambda s: (s, s))
    assert ask("Received 7 bread", 1)["action"]["qty"] == 7
    assert len(payloads) == 1
    p2 = ask("We received 2 bread", 1)
    assert len(payloads) == 2 and payloads[-1]["learnedHint"]["intent"] == "receive"
    assert p2["kind"] == "review" and state()["revision"] == 1
    undo = api.post("/api/plan", json={"revision": 1, "action": {"type": "undo"}}).json()
    api.post("/api/confirm", json={"token": undo["token"]}).raise_for_status()
    assert not state()["intentModels"] and not state()["phrases"]
    assert api.post("/api/confirm", json={"token": p2["token"]}).status_code == 409


@MODEL
def test_pack_review_cannot_commit_before_clarification_or_from_another_shop(api, monkeypatch):
    monkeypatch.setattr(
        planner, "extract", lambda *args: dict(type="receive", item="Eggs", qty=2, expiryDays=10)
    )
    p = api.post("/api/plan", json=dict(text=PACK, revision=0)).json()
    assert p["kind"] == "guide" and p["form"]["fields"][0]["min"] == 1
    assert "token" not in p
    assert api.post("/api/confirm", json={"token": p["receipt"]}).status_code == 409
    b = dict(text="6 eggs per packet", revision=0, receipt=p["receipt"])
    assert (
        api.post("/api/plan", json=b, headers={"x-tinkili-catalogue": "green"}).status_code == 409
    )
    review = api.post("/api/plan", json=b).json()
    assert review["action"]["qty"] == 12
    assert api.post("/api/plan", json=b).status_code == 409
    before = api.get("/api/shop").json()
    original = next(p for p in before["products"] if p["id"] == "eggs")
    saved = api.post("/api/confirm", json={"token": review["token"]}).json()
    eggs = next(p for p in saved["products"] if p["id"] == "eggs")

    def dated(item):
        return sum(
            batch["qty"]
            for batch in item["batches"]
            if batch["expiry"] == review["action"]["expiry"]
        )

    assert eggs["qty"] == original["qty"] + 12 == 42
    assert dated(eggs) == dated(original) + 12


@MODEL
@pytest.mark.parametrize(
    "text,raw",
    [
        ("Don't bill 2 bread", dict(type="sale", items=[{"item": "Bread", "qty": 2}])),
        ("Add 3 milk", dict(type="sale", items=[{"item": "Bread", "qty": 3}])),
        ("12 notebooks", dict(type="sale", items=[{"item": "Bread", "qty": 12}])),
        ("Change the price of tea", dict(type="product", item="Tea", price=89)),
        ("Change the price of bread to 15", dict(type="product", item="Milk", price=15)),
        ("Received 3 eggs", dict(type="receive", item="Eggs", qty=3, expiry="2028-01-01")),
    ],
)
def test_model_cannot_supply_unspoken_facts_or_ignore_a_negative(api, monkeypatch, text, raw):
    monkeypatch.setattr(planner, "extract", lambda *args: raw)
    before = api.get("/api/shop").json()
    r = api.post("/api/plan", json={"text": text, "revision": 0}).raise_for_status().json()
    assert r["kind"] == "clarify" and "token" not in r
    assert api.get("/api/shop").json() == before


@MODEL
def test_incorrect_generated_date_can_only_recover_a_verified_package_question(api, monkeypatch):
    monkeypatch.setattr(
        planner,
        "extract",
        lambda *args: dict(
            type="receive", item="Eggs", qty=2, unit="packet", expiry="2024-04-01", perPack=10
        ),
    )
    today = api.get("/api/shop").json()["today"]
    r = api.post("/api/plan", json={"text": PACK, "revision": 0}).raise_for_status().json()
    assert r["kind"] == "guide" and "token" not in r
    assert r["form"]["facts"][-1] == str(
        main.datetime.fromisoformat(today).date() + turn.timedelta(days=10)
    )
    assert "2024-04-01" not in str(r)


def test_credit_bill_local_account_link_and_conflicting_method():
    text = "आशा ने 2 मिल्क पैकेट्स और 1 ब्रेड लिया। 60 रुपये यूपीआई से दिए, बाकी उधार लिख दो।"
    proposal = {"paid": 60, "method": "upi", "due": "remaining"}
    shop = view(start(True, DAY), DAY)
    cat = language.Catalog(shop["products"], shop["accounts"])
    turn._sale_terms(proposal, text, cat)
    assert proposal == {"paid": 60, "method": "upi", "customer": "आशा"}
    with pytest.raises(ValueError):
        turn._sale_terms({**proposal, "customer": "Another"}, text, cat)
    with pytest.raises(ValueError):
        turn._sale_terms({**proposal, "method": "cash"}, text, cat)
