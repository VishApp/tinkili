"""Customer proposals use the current public catalogue and never sign off on an order."""

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant import encoder, retrieval, sarvam, semantics

TEXT = "Please pop 2 bread into my basket"
BREAD = dict(name="Bread", unit="loaf", source="2 bread")


@pytest.fixture
def buyer(tmp_path, monkeypatch):
    for key in ("K_SERVICE", "RAZORPAY_TEST_KEY_ID", "RAZORPAY_TEST_KEY_SECRET"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "basket.sqlite"))
    monkeypatch.setenv("TINKILI_INTERPRETER", "semantic")
    if not (encoder.ROOT / "model_quantized.onnx").exists():
        monkeypatch.setattr(retrieval, "shortlist", semantics.candidates)
    monkeypatch.setenv("SARVAM_API_KEY", "semantic-test")
    monkeypatch.setattr(sarvam.httpx, "post", lambda *a, **k: pytest.fail("Unexpected provider"))
    with TestClient(main.app) as client:
        yield client


@pytest.fixture
def provider(monkeypatch):
    requests, answers = [], []

    def respond(path, key, charge, paise, **kwargs):
        assert path == "v2/chat/completions" and key == "semantic-test"
        payload = kwargs["json"]
        assert payload["model"] == "sarvam-105b"
        schema = payload["response_format"]["json_schema"]
        if schema["name"] == "catalogue_evidence":
            data = json.loads(payload["messages"][1]["content"])
            assert "private trade label" not in str(data)
            charge(paise)
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "mentions": [data["text"]]
                                    if data["text"] in ("अमरूद", "दूध")
                                    else []
                                }
                            )
                        }
                    }
                ]
            }
        assert schema["name"] == "shopping_list" and schema["strict"]
        assert schema["schema"]["properties"]["items"]["minItems"] == 1
        request = json.loads(payload["messages"][1]["content"])
        assert set(request) == {"catalogue", "utterance"}
        assert all(set(p) == {"name", "unit"} for p in request["catalogue"])
        assert 1 <= len(request["catalogue"]) <= 32
        requests.append(request)
        charge(paise)
        result = answers.pop(0)
        if isinstance(result, list):
            result = {"intent": "basket", "items": result}
        return {"choices": [{"message": {"content": json.dumps(result)}, "finish_reason": "stop"}]}

    monkeypatch.setattr(sarvam, "post", respond)
    return requests, answers


def propose(c, text=TEXT, *, market=False, headers=None, lang="en-IN", revision=0):
    body = dict(text=text, lang=lang)
    if not market:
        body["revision"] = revision
    return c.post("/api/stores/list" if market else "/api/basket", headers=headers, json=body)


def test_exact_lists_stay_local_and_unsafe_requests_do_not_mutate(buyer):
    assert propose(buyer, "2 milk and 1 bread").json()["items"] == [
        dict(item="milk", qty=2),
        dict(item="bread", qty=1),
    ]
    assert propose(buyer, "२ दूध", lang="hi-IN").json() == {"items": [dict(item="milk", qty=2)]}
    for text in (
        "How much for 2 bread?",
        "Sold 2 milk",
        "add 2 milk to stock",
        "2 bread or 1 milk",
        "Don't add 2 bread",
        "2 bread tomorrow",
        "show revenue",
        "2 milk ₹50",
        "0 milk",
        "2 packets of eggs",
        "2 milk and 2 milk",
        "2.5 bread",
        "-2 bread",
        "Coconut oil 500ml",
    ):
        assert propose(buyer, text).status_code == 422, text
    assert buyer.get("/api/orders").json()["orders"] == []


@pytest.mark.parametrize("market", [True, False])
def test_only_matching_placed_order_teaches_a_buyer_phrase(buyer, provider, market):
    calls, answers = provider
    answers.extend([[BREAD]] * 3)
    for _ in range(2):
        proposal = propose(buyer, market=market).raise_for_status().json()
    assert len(calls) == 2 and buyer.get("/api/orders").json()["orders"] == []
    proof = proposal["wording"]["daily"] if market else proposal["wording"]
    headers = {"X-Tinkili-Catalogue": "daily"} if market else {}
    body = dict(revision=0, items=[dict(item="bread", qty=2)], requestId=uuid4().hex, wording=proof)
    buyer.post("/api/orders", headers=headers, json=body).raise_for_status()
    revision = buyer.get("/api/orders").json()["revision"]
    again = propose(buyer, TEXT.replace("2", "three"), market=market, revision=revision).json()
    assert again["items"][0]["qty"] == 3 and "wording" not in again
    assert len(calls) == 2
    assert propose(buyer, market=not market, revision=revision).status_code == 200
    assert len(calls) == 3


def test_dynamic_custom_product_translation_and_response_order(buyer, provider):
    shop = buyer.get("/api/shop").json()["shopId"]

    def rename(state):
        state["products"]["bread"].update(name="Guava", aliases=["private trade label"])
        return state, None

    main.app.state.db.transact(shop, rename)
    assert propose(buyer, "2 guava").json()["items"] == [dict(item="bread", qty=2)]
    calls, answers = provider
    answers.append(
        [
            dict(name="Milk", unit="pack", source="तीन दूध"),
            dict(name="Guava", unit="loaf", source="दो अमरूद"),
        ]
    )
    response = propose(buyer, "मेरी टोकरी में दो अमरूद और तीन दूध रख दीजिए", lang="hi-IN")
    assert response.raise_for_status().json() == {
        "items": [dict(item="bread", qty=2), dict(item="milk", qty=3)]
    }
    assert len(calls) == 1
    assert not any(s in str(calls) for s in ("Bread", "private trade label", "Asha", shop))
    assert buyer.get("/api/orders").json()["orders"] == []


def test_invited_customer_only_uses_the_authorized_catalogue(buyer, provider):
    calls, answers = provider
    headers = {"X-Tinkili-Catalogue": "nila"}
    shop = buyer.get("/api/shop", headers=headers).json()["shopId"]
    invite = buyer.post("/api/invite", headers=headers, json={}).json()
    with TestClient(main.app) as guest:
        guest.post("/api/join", json={"token": invite["token"]}).raise_for_status()
        link = {"X-Tinkili-Shop": shop}
        assert propose(guest, market=True, headers=link).status_code == 403
        assert propose(guest, headers=link, revision=999).status_code == 409
        assert not calls
        answers.append([BREAD])
        assert propose(guest, headers=link).status_code == 200
        products = guest.get("/api/orders", headers=link).json()["products"]
        assert {(p["name"], p["unit"]) for p in calls[0]["catalogue"]} == {
            (p["name"], p["unit"]) for p in products
        }
        buyer.post("/api/disconnect", headers=headers, json={}).raise_for_status()
        assert propose(guest, headers=link).status_code == 403
        assert len(calls) == 1


@pytest.mark.parametrize(
    "text,answer",
    [
        (TEXT, [dict(BREAD, qty=3)]),
        (TEXT, [dict(BREAD, name="Milk", unit="pack")]),
        (TEXT, [dict(BREAD, name="Unlisted")]),
        (TEXT, [dict(BREAD, source="3 bread")]),
        (TEXT, [dict(BREAD, unit="pack")]),
        (TEXT, [dict(BREAD, source="2")]),
        (TEXT, [BREAD, BREAD]),
        (TEXT, {"intent": "clarify"}),
        (TEXT, {"intent": "sale", "items": [BREAD]}),
        (TEXT, {"intent": "basket", "items": [BREAD], "total": 0}),
        (TEXT, [None]),
        ("Please pop 2 bread and 1 milk in my basket", [BREAD]),
        ("Please pop 2 bread and milk in my basket", [BREAD]),
        (
            "Please pop 2 packets of bread into my basket",
            [dict(BREAD, source="2 packets of bread")],
        ),
    ],
)
def test_decline_incomplete_or_ungrounded_provider_results(buyer, provider, text, answer):
    provider[1].append(answer)
    assert propose(buyer, text).status_code == 422
    assert buyer.get("/api/orders").json()["orders"] == []


def test_ambiguous_product_or_pack_never_falls_back_to_a_guess(buyer, provider):
    shop = buyer.get("/api/shop").json()["shopId"]

    def variants(state):
        state["products"]["bread"].update(name="Semolina 250g", unit="pack")
        state["products"]["milk"].update(name="Semolina 500g", unit="pack")
        return state, None

    main.app.state.db.transact(shop, variants)
    assert propose(buyer, "2 semolina").status_code == 422
    provider[1].append([dict(name="Semolina 250g", unit="pack", source="2 semolina")])
    assert propose(buyer, "Please pop 2 semolina into my cart").status_code == 422
    assert propose(buyer, "2 Semolina 500g").json()["items"] == [dict(item="milk", qty=2)]
    assert buyer.get("/api/orders").json()["orders"] == []


def test_provider_cannot_overwrite_the_buyers_live_revision(buyer, provider, monkeypatch):
    buyer.get("/api/orders").raise_for_status()
    real = sarvam.post
    provider[1].append([BREAD])

    def during(*args, **kwargs):
        items = [dict(item="bread", qty=1)]
        body = dict(revision=0, requestId=uuid4().hex, items=items)
        buyer.post("/api/orders", json=body).raise_for_status()
        return real(*args, **kwargs)

    monkeypatch.setattr(sarvam, "post", during)
    assert propose(buyer).status_code == 409
    orders = buyer.get("/api/orders").json()["orders"]
    assert len(orders) == 1 and orders[0]["items"][0]["qty"] == 1


@pytest.mark.parametrize("phrase", ["2 dragonfruit", "2 पपीता", "2 green guava"])
def test_wrong_product_cannot_be_substituted(buyer, provider, phrase):
    shop = buyer.get("/api/shop").json()["shopId"]

    def rename(state):
        state["products"]["bread"].update(name="Guava", aliases=[])
        return state, None

    main.app.state.db.transact(shop, rename)
    provider[1].append([dict(name="Guava", unit="loaf", source=phrase)])
    assert propose(buyer, "Please pop " + phrase + " into my basket").status_code == 422
    assert buyer.get("/api/orders").json()["orders"] == []


@pytest.mark.parametrize(
    "text,status",
    [
        ("Could you put 3 of the bread in my bag?", 200),
        ("Please pop 3 boxes of bread in the bag", 422),
        ("Please pop 3 bread and 2 tea in my bag", 422),
        ("Please pop 3 stale bread in the bag", 422),
    ],
)
def test_noun_only_quote_can_only_use_an_adjacent_explicit_count(buyer, provider, text, status):
    provider[1].append([dict(BREAD, source="bread")])
    response = propose(buyer, text)
    assert response.status_code == status
    if status == 200:
        assert response.json()["items"] == [dict(item="bread", qty=3)]
    assert buyer.get("/api/orders").json()["orders"] == []


def test_same_brand_different_product_is_never_a_match(buyer, provider):
    shop = buyer.get("/api/shop").json()["shopId"]

    def rename(state):
        state["products"]["bread"].update(name="Coral Beans", aliases=[])
        return state, None

    main.app.state.db.transact(shop, rename)
    provider[1].append([dict(name="Coral Beans", unit="loaf", source="4 Coral Peas")])
    assert propose(buyer, "Please pop 4 Coral Peas into my bag").status_code == 422
    assert buyer.get("/api/orders").json()["orders"] == []
