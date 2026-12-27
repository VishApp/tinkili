"""Only server-verified and confirmed interpretations can bypass another model call."""

import json
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant import language, patterns, sarvam
from app.orders import wording
from app.platform import auth
from app.shop.domain import IST

Q = "Can you add 2 extra bread B1 to the stock?"
DELIVERY = "New stock has came for the milk. Can we add it like 5 extra milk packets?"
BASKET = "Please pop 2 bread into my basket"
KEY = "isolated-language-test"
DAY = datetime(2026, 12, 27, 11, 0, tzinfo=IST)
DAILY = {"X-Tinkili-Catalogue": "daily"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "language.sqlite"))
    # This fixture exercises the local parser or its legacy provider contract.
    monkeypatch.setenv("TINKILI_INTERPRETER", "offline")
    monkeypatch.setenv("SARVAM_API_KEY", KEY)
    monkeypatch.setattr(main, "now", lambda: DAY)
    monkeypatch.setattr(sarvam.httpx, "post", lambda *a, **kw: pytest.fail("Unexpected provider"))
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def model(monkeypatch):
    calls, answers = [], []

    def respond(path, key, charge, paise, **params):
        assert path == "v2/chat/completions" and key == KEY
        charge(paise)
        payload = params["json"]
        assert payload["model"] == "sarvam-105b"
        assert payload["response_format"]["json_schema"]["name"] == "single_item_intent"
        calls.append(json.loads(payload["messages"][1]["content"]))
        return {"choices": [{"message": {"content": json.dumps(answers.pop(0))}}]}

    monkeypatch.setattr(sarvam, "post", respond)
    return calls, answers


def choice(intent="receive", qty=2, item="Bread"):
    return dict(intent=intent, item=item, qty=qty)


def ask(c, text=Q, **args):
    revision = c.get("/api/shop").json()["revision"]
    return (
        c.post("/api/plan", json=dict(revision=revision, text=text, **args))
        .raise_for_status()
        .json()
    )


def confirm(c, review):
    return c.post("/api/confirm", json=dict(token=review["token"])).raise_for_status().json()


def snapshot(c):
    shop = c.get("/api/shop").json()
    assert "phrases" not in shop and "pending" not in shop
    return main.app.state.db.transact(shop["shopId"], lambda s: (s, s))


def test_simple_arrival_and_polite_stock_request_stay_local(client):
    plan = ask(client, "5 milk packets arrived. Can we add them to stock?")
    assert plan["action"] == dict(type="receive", item="milk", qty=5)
    assert "route" not in plan


def test_delivery_context_with_repeated_product_and_changed_quantity(client, model):
    calls, answers = model
    answers.append(choice(qty=5, item="Milk"))
    draft = {"type": "sale", "items": [dict(item="bread", qty=2)], "method": "cash"}
    plan = ask(client, DELIVERY, draft=draft, context=dict(kind="sales", period="day"))
    assert plan["action"] == dict(type="receive", item="milk", qty=5)
    assert plan["lines"][0] == "9 → 14 available" and plan["route"] == "model"
    assert calls == [dict(utterance=DELIVERY, product="Milk", unit="pack")]
    assert not snapshot(client).get("phrases") and snapshot(client)["revision"] == 0
    assert confirm(client, plan)["revision"] == confirm(client, plan)["revision"] == 1
    again = ask(client, DELIVERY.replace("5", "three").replace(". Can", ", can"))
    assert again["action"] == dict(type="receive", item="milk", qty=3)
    assert again["route"] == "remembered" and again["lines"][0] == "14 → 17 available"
    assert len(calls) == 1
    client.post("/api/discard", json={"token": again["receipt"]}).raise_for_status()
    assert snapshot(client)["revision"] == 1


@pytest.mark.parametrize(
    ("text", "item"),
    [
        ("Some bread came in. Please add three more loaves of bread.", "Bread"),
        ("The milk delivery is here, could you put 3 packets of milk in inventory?", "Milk"),
        ("I received 3 packets of milk. Can you add them to stock?", "Milk"),
        ("New stock came for blue milk and can we add 3 milk packets?", "Milk"),
        ("Milk came in can we add three extra packets", "Milk"),
        ("Can we add 3 extra milk packets to stock?", "Milk"),
    ],
)
def test_positive_stock_requests_allow_only_a_verified_delivery(client, model, text, item):
    calls, answers = model
    answers.append(choice(qty=3, item=item))
    plan = ask(client, text)
    assert plan["action"] == dict(type="receive", item=item.lower(), qty=3)
    assert len(calls) == 1 and calls[0]["utterance"] == text


@pytest.mark.parametrize(
    "text",
    [
        "New stock came for milk. Can we add 5 extra bread?",
        "We received 3 milk. Can we add 5 extra milk packets?",
        "Milk arrived. Can we add 5 milk milk packets?",
        "Milk arrived. Can we add 5 milk to the bill?",
        "Milk arrived. Can we add 5 milk to the buy list?",
        "Milk arrived. Can we add 5 milk to the customer's order?",
        "Milk arrived. Can we add 5 bottles of milk?",
        "Milk arrived. Can we add 5 milk 1L?",
        "Milk arrived. Can we add 5 milk at B1?",
        "Milk arrived. Can we add 5 packets of milk from Ravi?",
        "Milk arrived. Can we add 5 packets for ₹100?",
        "Milk arrived. Can we add 5 packets on credit?",
        "Milk arrived. Can we add 2.5 packets?",
        "Milk arrived. Can we add -5 packets?",
        "Milk arrived. Can we add 0 packets?",
        "Milk arrived. Can we add it?",
        "Milk has not arrived. Can we add 5 packets?",
        "If milk came, can we add 5 milk packets?",
        "Milk arrived last week. Can we add 5 milk packets?",
        "Milk arrived. Can we add 5 packets tomorrow?",
        "I delivered 5 milk packets. Can we add it to stock?",
        "Milk hasn't arrived. Can we add 5 more milk packets?",
        "Milk won't come. Can we add 5 milk packets?",
        "Milk delivery got cancelled. Can we add 5 extra milk packets?",
        "Milk may come. Can we add 5 more milk packets?",
        "Milk will come later. Can we add 5 milk packets?",
        "Milk arrived. Can we add 5 chocolate packets?",
        "Milk arrived. Can we add 5 extra milk packets to this month's sales?",
    ],
)
def test_conflicting_delivery_details_never_fall_through_to_a_model(client, text):
    plan = ask(client, text)
    assert plan["kind"] == "clarify" and "token" not in plan
    assert not snapshot(client)["pending"] and not snapshot(client).get("phrases")


def test_delivery_clauses_require_one_unambiguous_product_and_do_not_apply_to_baskets():
    user = auth.Principal("one", "shop", True, "judge", "local")
    milk = dict(id="milk", name="Milk", unit="pack")
    other = dict(id="other", name="Milk 1L", unit="pack")
    clauses = DELIVERY.split(". ")
    for scope in ("counter", "basket", "market"):
        assert patterns.bind(DELIVERY, [milk], user, KEY, "en", scope) is None
    assert (
        patterns.bind(DELIVERY, [milk, other], user, KEY, "en", "counter", clauses=clauses) is None
    )


def test_stock_question_stays_read_only_after_similar_delivery(client, model, monkeypatch):
    model[1].append(choice(qty=5, item="Milk"))
    confirm(client, ask(client, DELIVERY))
    reports = []

    def report(text, cat, key, charge, read_only):
        assert read_only
        reports.append(text)
        return {"type": "query", "topic": "stock"}

    monkeypatch.setattr(language, "_model", report)
    question = "Milk arrived. Did we add 5 milk packets?"
    result = ask(client, question)
    assert reports == [question] and len(model[0]) == 1 and "token" not in result


def test_reuse_after_confirm_and_revoke_on_undo(client, model, monkeypatch):
    calls, answers = model
    answers.extend([choice(), choice()])
    first = ask(client)
    assert first["route"] == "model" and first["lines"][0] == "6 → 8 available"
    assert not snapshot(client).get("phrases")
    assert calls == [{"utterance": Q, "product": "Bread", "unit": "loaf"}]
    assert confirm(client, first)["revision"] == confirm(client, first)["revision"] == 1
    memory = snapshot(client)["phrases"]
    assert len(memory) == 1 and len(next(iter(memory))) == 64
    assert set(next(iter(memory.values()))) == {"intent", "until"}
    assert not any(token in json.dumps(memory) for token in [Q, "bread", "qty", KEY, "price"])
    with monkeypatch.context() as mp:
        mp.setattr(main.store, "UID_CALLS", 0)
        nxt = ask(client, Q.replace("2", "five"))
        assert nxt["route"] == "remembered" and nxt["lines"][0] == "8 → 13 available"
        assert nxt["token"] != first["token"] and len(calls) == 1
        assert ask(client, Q.replace("2", "3").replace("B1", "B2"))["kind"] == "clarify"
    assert snapshot(client)["revision"] == 1
    confirm(client, ask(client, "undo"))
    assert not snapshot(client).get("phrases")
    assert ask(client)["route"] == "model" and len(calls) == 2


def test_cancel_correction_stale_token_and_manual_entry_teach_nothing(client, model):
    calls, answers = model
    answers.extend([choice(), choice(), choice()])
    cancelled = ask(client)
    client.post("/api/discard", json={"token": cancelled["receipt"]}).raise_for_status()
    first = ask(client)
    revised = ask(client, "Actually make that 4", receipt=first["receipt"])
    assert client.post("/api/confirm", json={"token": first["token"]}).status_code == 409
    assert confirm(client, revised)["revision"] == 1
    assert not snapshot(client).get("phrases")
    proposal = ask(client)
    manual = client.post("/api/plan", json={"revision": 1, "action": proposal["action"]}).json()
    confirm(client, manual)
    assert not snapshot(client).get("phrases") and len(calls) == 3


@pytest.mark.parametrize(
    "answer",
    [
        choice(qty=1),
        choice(qty=0),
        choice(qty=True),
        choice(item="Milk"),
        choice(intent="sale"),
        choice(intent="buy"),
        choice(intent="clarify"),
        {**choice(), "cost": 12},
        None,
        {},
        [],
    ],
)
def test_wrong_model_output_cannot_reach_review_or_memory(client, model, answer):
    model[1].append(answer)
    result = ask(client)
    assert result["kind"] == "clarify" and "token" not in result
    assert not snapshot(client).get("phrases") and not snapshot(client)["pending"]


@pytest.mark.parametrize(
    "text",
    [
        "Add 2 extra bread B2 to stock",
        "Add 2 extra bread and milk to stock",
        "Add 2 extra bread 500g to stock",
        "Add 2 extra bread or 4 to stock",
        "Add 2 extra cartons of bread to stock",
        "Don't add 2 extra bread to stock",
        "Add 2 extra bottles of bread to stock",
        "Add 2 extra bread B1 B2 to stock",
        "Add 2 extra bread at ₹20 to stock",
        "Add 2 extra bread from Ravi to stock",
        "Add 0 extra bread to stock",
        "Add 2.5 extra bread to stock",
        "Add extra bread B1 to stock",
    ],
)
def test_missing_conflicting_or_financial_details_do_not_call_model(client, text):
    assert ask(client, text)["kind"] == "clarify"
    assert not snapshot(client)["pending"]


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("The supplier dropped off another 2 loaves of bread", "receive"),
        ("दो एक्स्ट्रा ब्रेड स्टॉक में जोड़ दो", "receive"),
        ("രണ്ട് എക്സ്ട്രാ ബ്രെഡ് സ്റ്റോക്കിൽ ചേർക്കൂ", "receive"),
        ("Can you bill 2 extra bread?", "sale"),
        ("Add 2 extra bread to the buy list", "buy"),
    ],
)
def test_model_interprets_unfamiliar_wording_once(client, model, text, intent):
    calls, answers = model
    answers.append(choice(intent))
    proposal = ask(client, text)
    assert proposal["action"]["type"] == intent
    confirm(client, proposal)
    assert ask(client, text)["route"] == "remembered"
    assert len(calls) == 1


def test_input_and_catalogue_change_invalidate_the_pattern(client, model):
    calls, answers = model
    answers.extend([choice(), choice(), choice(), choice(item="Milk")])
    confirm(client, ask(client))
    assert ask(client, inputLang="hi-IN")["route"] == "model"
    assert ask(client, Q.replace("extra", "additional"))["route"] == "model"
    assert ask(client, Q.replace("bread B1", "milk B2"))["route"] == "model"
    assert len(calls) == 4
    assert "एक्स्ट्रा" in language.normalize("दो एक्स्ट्रा ब्रेड")
    assert ask(client, "Add 2 more bread B1 to stock")["kind"] == "review"


def test_pattern_scope_expiry_and_capacity(monkeypatch):
    user = auth.Principal("one", "shop", True, "judge", "local")
    product = dict(id="bread", name="Bread", shelf="B1", unit="loaf")

    def fingerprint(p=product, u=user, key=KEY, language="en-IN", scope="counter"):
        return patterns.bind(Q, [p], u, key, language, scope).fingerprint

    assert (
        len(
            {
                fingerprint(),
                fingerprint(u=replace(user, shop_id="other")),
                fingerprint(u=replace(user, role="shopper")),
                fingerprint(u=replace(user, uid="two")),
                fingerprint(p=dict(product, id="another")),
                fingerprint(p=dict(product, unit="box")),
                fingerprint(scope="basket"),
                fingerprint(language="ml-IN"),
            }
        )
        == 8
    )
    assert fingerprint() == fingerprint(key="rotated")
    assert patterns.bind(Q, [product, dict(product, id="two")], user, KEY, "en", "counter") is None
    now = 1_000_000
    state = {}
    for i in range(patterns.LIMIT + 2):
        patterns.save(state, str(i), "receive", now + i)
    assert len(state["phrases"]) == patterns.LIMIT and "0" not in state["phrases"]
    binding = patterns.bind(Q, [product], user, KEY, "en", "counter")
    patterns.save(state, binding.fingerprint, "receive", now + 100)
    monkeypatch.setattr(patterns.time, "time", lambda: now + 100 + patterns.LIFETIME)
    assert binding.recall(state["phrases"], ("receive",)) is None


def basket(c, text=BASKET, market=False):
    data = {"lang": "en-IN", "text": text}
    if not market:
        data["revision"] = c.get("/api/shop").json()["revision"]
    return (
        c.post("/api/stores/list" if market else "/api/basket", json=data).raise_for_status().json()
    )


@pytest.mark.parametrize("market", [False, True])
def test_match_confirmed_shopper_wording_only_inside_its_own_scope(client, model, market):
    calls, answers = model
    answers.extend([choice("basket")] * 3)
    result = basket(client, market=market)
    proof = result["wording"]["daily"] if market else result["wording"]
    assert "wording" in basket(client, market=market)
    assert len(calls) == 2
    body = dict(revision=0, requestId=uuid4().hex, items=[dict(item="bread", qty=2)], wording=proof)
    headers = DAILY if market else {}
    client.post("/api/orders", headers=headers, json=body).raise_for_status()
    body.pop("wording")
    client.post("/api/orders", headers=headers, json=body).raise_for_status()
    result = basket(client, BASKET.replace("2", "three"), market)
    assert result["items"][0]["qty"] == 3 and "wording" not in result
    assert len(calls) == 2
    assert "wording" in basket(client, market=not market)
    assert len(calls) == 3


def test_edited_or_wrong_shopper_does_not_teach(client, model):
    calls, answers = model
    answers.extend([choice("basket")] * 2)
    proof = basket(client)["wording"]
    body = dict(revision=0, requestId=uuid4().hex, items=[dict(item="bread", qty=3)], wording=proof)
    client.post("/api/orders", json=body).raise_for_status()
    assert not snapshot(client).get("phrases")
    assert "wording" in basket(client) and len(calls) == 2


def test_ticket_bound_to_user_shop_expiry_and_actual_product(monkeypatch):
    user = auth.Principal("one", "shop", True, "judge", "local")
    line = dict(item="bread", name="Bread", unit="loaf", qty=2)
    ticket = wording.issue(KEY, user, line, "b" * 64)
    state = {}
    for changed in (
        dict(line, qty=3),
        dict(line, name="Bun"),
        dict(line, unit="piece"),
        dict(line, item="other"),
    ):
        wording.accept(state, KEY, user, [changed], ticket)
    for u in (
        replace(user, shop_id="other"),
        replace(user, uid="other"),
        replace(user, role="shopper"),
    ):
        wording.accept(state, KEY, u, [line], ticket)
    wording.accept(state, KEY, user, [line], ticket[:-1] + "x")
    wording.accept(state, KEY, user, [line, line], ticket)
    monkeypatch.setattr(wording.time, "time", lambda: int(ticket.split(".")[0]))
    wording.accept(state, KEY, user, [line], ticket)
    assert not state


def test_known_account_is_not_flattened_into_plain_sale(client, monkeypatch):
    def full(text, cat, key, charge, read_only):
        return {"type": "sale", "customer": "asha", "items": [dict(item="bread", qty=2)]}

    monkeypatch.setattr(language, "_model", full)
    first = ask(client, "Asha took 2 extra bread")
    assert first["action"]["customer"] == "asha"
    confirm(client, first)
    assert not snapshot(client).get("phrases")


def test_factual_question_never_reuses_an_earlier_receipt(client, model):
    model[1].append(choice())
    confirm(client, ask(client, "2 extra loaves of bread arrived"))
    for end in "?？؟":
        a = ask(client, "5 extra loaves of bread arrived" + end)
        assert a["kind"] == "clarify" and "token" not in a
    assert len(model[0]) == 1


def test_confirmed_customer_wording_cannot_displace_shopkeeper():
    state = {}
    patterns.save(state, "counter", "sale", 0)
    for i in range(2 * patterns.LIMIT):
        patterns.save(state, str(i), "basket", i)
    assert len(state["phrases"]) == 1 + patterns.LIMIT
    assert state["phrases"]["counter"]["intent"] == "sale"


def test_recall_survives_restart_and_never_exposes_memory_in_catalogue(client, model):
    model[1].append(choice())
    confirm(client, ask(client))
    before = snapshot(client)
    private = next(iter(before["phrases"]))
    main.app.state.db = main.store.SQLiteStore(main.app.state.db.path)
    assert ask(client)["route"] == "remembered"
    for endpoint in ("shop", "stores", "orders"):
        response = client.get("/api/" + endpoint).raise_for_status().text
        assert private not in response and "phrases" not in response
    reset = (
        client.post("/api/plan", json=dict(revision=1, action={"type": "reset"}))
        .raise_for_status()
        .json()
    )
    confirm(client, reset)
    assert not snapshot(client).get("phrases")


@pytest.mark.parametrize(
    ("text", "item", "qty"),
    [
        (Q, "Bread", 1),
        (Q, "Milk", 2),
        ("The supplier dropped off bread", "Bread", 8),
        ("The supplier dropped off bread at B1", "Bread", 1),
        ("Delivered 4 milk and 2 bread", "Bread", 2),
        ("The supplier dropped off 2 loaves at B2", "Bread", 2),
    ],
)
def test_general_model_must_not_take_quantity_from_shelf_or_drop_an_item(client, text, item, qty):
    cat = language.Catalog(client.get("/api/shop").json()["products"], [])
    with pytest.raises(language._Unclear):
        language._validate(dict(type="receive", item=item, qty=qty), cat, text)


def test_budget_failure_and_invalid_replay_never_save(client, monkeypatch):
    monkeypatch.setattr(main.store, "UID_CALLS", 0)
    assert client.post("/api/plan", json={"revision": 0, "text": Q}).status_code == 429
    assert not snapshot(client).get("phrases") and not snapshot(client)["pending"]
    assert ask(client, "Received 2 bread")["kind"] == "review"


def test_active_bill_remains_independent_and_shared_memory_never_executes(client, model):
    model[1].append(choice())
    draft = {"type": "sale", "items": [dict(item="milk", qty=1)], "method": "cash"}
    proposal = ask(client, draft=draft)
    confirm(client, proposal)
    changed = ask(client, Q.replace("2", "3"), draft=draft)
    assert changed["route"] == "remembered" and changed["kind"] == "review"
    assert changed["action"] == dict(type="receive", item="bread", qty=3)
    shop = client.get("/api/shop").json()
    assert shop["reports"]["day"]["sales"] == 0
    assert next(p for p in shop["products"] if p["id"] == "bread")["qty"] == 8


def test_saved_pattern_works_after_firestore_roundtrip(client, model, monkeypatch):
    import os
    import re

    host = os.environ.get("TINKILI_TEST_EMULATOR")
    if not host:
        pytest.skip("Requires local Firestore emulator")
    assert re.fullmatch(r"127\.0\.0\.1:\d+", host)
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", host)
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import firestore

    monkeypatch.setattr(main.store, "SHOPS", "check_" + uuid4().hex)
    with closing(
        firestore.Client(project="demo-tinkili", credentials=AnonymousCredentials())
    ) as db:
        monkeypatch.setattr(main.app.state, "db", main.store.FirestoreStore(db))
        model[1].append(choice())
        confirm(client, ask(client))
        assert ask(client, Q.replace("2", "5"))["route"] == "remembered"
        assert len(model[0]) == 1 and len(snapshot(client)["phrases"]) == 1


def test_undo_restores_a_pattern_that_existed_before_the_change(client, model):
    calls, answers = model
    answers.append(choice())
    review = ask(client)
    assert review["route"] == "model"
    sid = client.get("/api/shop").json()["shopId"]
    colleague = {"until": int(DAY.timestamp()) + 60, "intent": "receive"}

    def colleague_confirms_same_wording(state):
        fingerprint = state["pending"][next(iter(state["pending"]))]["phrase"]
        state["phrases"] = {fingerprint: colleague}
        return state, fingerprint

    fingerprint = main.app.state.db.transact(sid, colleague_confirms_same_wording)
    confirm(client, review)
    assert snapshot(client)["phrases"][fingerprint] != colleague
    confirm(client, ask(client, "undo"))
    assert snapshot(client)["phrases"] == {fingerprint: colleague}
