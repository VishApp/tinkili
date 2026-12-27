"""A nickname is learned only from the merchant's pick plus a confirmed review, per shop."""

import importlib

import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant import aliases, encoder, evidence, planner
from app.platform.auth import Principal

MODEL = pytest.mark.skipif(
    not (encoder.ROOT / "model_quantized.onnx").exists(), reason="requires installed encoder"
)


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "qa.db"))
    monkeypatch.setenv("TINKILI_INTERPRETER", "semantic")
    monkeypatch.setenv("SARVAM_API_KEY", "test-contract")
    with TestClient(main.app) as c:
        yield c


def state(shop_id):
    return main.app.state.db.transact(shop_id, lambda s: (s, s))


@MODEL
def test_pick_confirm_restart_reuse_correct_revoke_and_isolate(api, monkeypatch, tmp_path):
    proposals = []
    verifier = []

    def extract(data, *args):
        proposals.append(data["utterance"])
        data["extracted"] = True  # mirrors planner.extract after a schema-valid model reply
        qty = int(data["utterance"].split()[0])
        return dict(type="sale", items=[dict(item="Tea", qty=qty)])

    def verify(text, names, *args):
        verifier.append(text)
        return ["kadak patti"]

    monkeypatch.setattr(planner, "extract", extract)
    monkeypatch.setattr(evidence, "verify_match", verify)
    shop = api.get("/api/shop").json()
    sid = shop["shopId"]

    first = api.post("/api/plan", json={"text": "2 kadak patti", "revision": 0}).json()
    assert first["kind"] == "choose" and "token" not in first
    assert first["options"][0]["id"] == "tea" and first["phrase"] == "kadak patti"
    assert state(sid)["revision"] == 0 and aliases.TABLE not in state(sid)

    # A ticket cannot be replayed with other words, another product or from another shop.
    for body in (
        {"text": "3 kadak patti", "pick": {"ticket": first["ticket"], "item": "tea"}},
        {"text": "2 kadak patti", "pick": {"ticket": first["ticket"], "item": "milk"}},
        {"text": "2 kadak patti", "pick": {"ticket": first["ticket"][:-4] + "AAAA", "item": "tea"}},
    ):
        r = api.post("/api/plan", json={**body, "revision": 0}).json()
        assert r["kind"] == "clarify"
    other = api.post(
        "/api/plan",
        json={"text": "2 kadak patti", "revision": 0, "pick": {"ticket": first["ticket"], "item": "tea"}},
        headers={"x-tinkili-catalogue": "green"},
    ).json()
    assert other["kind"] == "clarify"

    picked = api.post(
        "/api/plan",
        json={"text": "2 kadak patti", "revision": 0, "pick": {"ticket": first["ticket"], "item": "tea"}},
    ).json()
    assert picked["kind"] == "review"
    assert aliases.TABLE not in state(sid), "Choosing alone must not learn"
    api.post("/api/confirm", json={"token": picked["token"]}).raise_for_status()
    learned = state(sid)[aliases.TABLE]["kadak patti"]
    assert learned["item"] == "tea" and learned["source"] == "merchant-choice"
    assert "kadak" not in learned["by"] and learned["confirmations"] == 1

    # Simulate a process restart: reload the app module state from the same database.
    importlib.reload(main)
    with TestClient(main.app, cookies=dict(api.cookies)) as fresh:
        assert fresh.get("/api/shop").json()["shopId"] == sid
        calls = len(verifier)
        again = fresh.post("/api/plan", json={"text": "5 kadak patti", "revision": 1}).json()
        assert again["kind"] == "review" and again["action"]["items"][0]["item"] == "tea"
        assert len(verifier) == calls, "A learned name needs no second verification call"
        listed = fresh.get("/api/learned-names").json()
        assert listed[0]["phrase"] == "kadak patti" and listed[0]["product"] == "Tea"

        # The other demo shop never sees the nickname.
        green = fresh.get("/api/learned-names", headers={"x-tinkili-catalogue": "green"}).json()
        assert green == []

        gone = fresh.post("/api/learned-names/forget", json={"phrase": "kadak patti"}).json()
        assert gone["forgotten"] and gone["names"] == []
        stale = fresh.post("/api/confirm", json={"token": again["token"]})
        assert stale.status_code == 409
        asked = fresh.post(
            "/api/plan", json={"text": "5 kadak patti", "revision": gone["revision"]}
        ).json()
        assert asked["kind"] == "choose"


def test_refuses_numbers_units_negations_and_taken_names():
    shop = {
        "products": {
            "tea": {"name": "Tea", "aliases": [], "unit": "box"},
            "milk": {"name": "Milk", "aliases": ["blue milk"], "unit": "pack"},
        },
        "accounts": {"a": {"name": "Asha", "aliases": []}},
    }
    assert aliases.reason_to_refuse(shop, "2 packets", "tea") == "number"
    assert aliases.reason_to_refuse(shop, "kg", "tea") == "unit"
    assert aliases.reason_to_refuse(shop, "not tea", "tea") == "unsafe"
    assert aliases.reason_to_refuse(shop, "blue milk", "tea") == "taken"
    assert aliases.reason_to_refuse(shop, "asha", "tea") == "account"
    assert aliases.reason_to_refuse(shop, "kadak patti", "ghost") == "product"
    assert aliases.reason_to_refuse(shop, "kadak patti", "tea") is None


def test_conflicting_confirmation_replaces_with_provenance_and_undo():
    shop = {
        "products": {
            "tea": {"name": "Tea", "aliases": []},
            "coffee": {"name": "Coffee", "aliases": []},
        },
        "accounts": {},
    }
    user = Principal(uid="u1", shop_id="s1", demo=True, role="owner", ip="")
    assert aliases.record(shop, "kaapi", "tea", user, "r1", now=1) == {"kaapi": None}
    aliases.record(shop, "kaapi", "tea", user, "r2", now=2)
    assert shop[aliases.TABLE]["kaapi"]["confirmations"] == 2
    undo = aliases.record(shop, "kaapi", "coffee", user, "r3", now=3)
    entry = shop[aliases.TABLE]["kaapi"]
    assert entry["item"] == "coffee" and entry["confirmations"] == 1
    assert entry["replaced"][0]["item"] == "tea" and entry["replaced"][0]["confirmations"] == 2
    assert undo["kaapi"]["item"] == "tea"
    assert aliases.active(shop) == {"kaapi": "coffee"}
    shop["products"].pop("coffee")
    assert aliases.active(shop) == {}


@MODEL
def test_two_new_names_in_one_request_converge_and_both_are_learned(api, monkeypatch):
    spans = {"Tea": "kadak patti", "Milk": "subah wala"}

    def extract(data, *args):
        data["extracted"] = True
        return dict(type="sale", items=[dict(item="Tea", qty=2), dict(item="Milk", qty=1)])

    monkeypatch.setattr(planner, "extract", extract)
    monkeypatch.setattr(evidence, "verify_match", lambda text, names, *a: [spans[n] for n in names])
    sid = api.get("/api/shop").json()["shopId"]
    text = "2 kadak patti and 1 subah wala"
    first = api.post("/api/plan", json={"text": text, "revision": 0}).json()
    assert first["kind"] == "choose"
    pick = {"ticket": first["ticket"], "item": first["options"][0]["id"]}
    second = api.post("/api/plan", json={"text": text, "revision": 0, "pick": pick}).json()
    assert second["kind"] == "choose" and second["phrase"] != first["phrase"]
    pick = {"ticket": second["ticket"], "item": second["options"][0]["id"]}
    review = api.post("/api/plan", json={"text": text, "revision": 0, "pick": pick}).json()
    assert review["kind"] == "review"
    api.post("/api/confirm", json={"token": review["token"]}).raise_for_status()
    assert aliases.active(state(sid)) == {"kadak patti": "tea", "subah wala": "milk"}


def test_forgotten_name_is_not_restored_by_undo_and_real_names_win():
    shop = {
        "products": {
            "tea": {"name": "Tea", "aliases": []},
            "coffee": {"name": "Coffee", "aliases": []},
        },
        "accounts": {},
    }
    user = Principal(uid="u1", shop_id="s1", demo=True, role="owner", ip="")
    aliases.record(shop, "kaapi", "tea", user, "r1", now=1)
    shop["undo"] = {aliases.TABLE: aliases.record(shop, "kaapi", "coffee", user, "r2", now=2)}
    aliases.revoke(shop, "kaapi")
    assert shop["undo"][aliases.TABLE] == {"kaapi": None}
    aliases.record(shop, "cola", "tea", user, "r3", now=3)
    assert aliases.active(shop) == {"cola": "tea"}
    shop["products"]["cola"] = {"name": "Cola", "aliases": []}
    assert aliases.active(shop) == {}


@MODEL
def test_name_picked_before_a_delivery_follow_up_is_learned_on_confirm(api, monkeypatch):
    def extract(data, *args):
        data["extracted"] = True
        if data["utterance"] == "unpaid":
            return dict(type="receive", paid=0)
        return dict(type="receive", item="Tea", qty=5, supplier="Ravi")

    monkeypatch.setattr(planner, "extract", extract)
    monkeypatch.setattr(planner, "ledger_move", lambda *a, **k: {"direction": "other"})
    monkeypatch.setattr(evidence, "verify_match", lambda *a: ["kadak patti"])
    text = "received 5 kadak patti from Ravi"
    first = api.post("/api/plan", json={"text": text, "revision": 0}).json()
    assert first["kind"] == "choose"
    pick = {"ticket": first["ticket"], "item": "tea"}
    guide = api.post("/api/plan", json={"text": text, "revision": 0, "pick": pick}).json()
    assert guide["kind"] == "guide" and guide["receipt"]
    review = api.post(
        "/api/plan", json={"text": "unpaid", "revision": 0, "receipt": guide["receipt"]}
    ).json()
    assert review["kind"] == "review"
    assert api.get("/api/learned-names").json() == []
    api.post("/api/confirm", json={"token": review["token"]}).raise_for_status()
    learned = api.get("/api/learned-names").json()
    assert [(row["phrase"], row["item"]) for row in learned] == [("kadak patti", "tea")]


@MODEL
def test_a_question_does_not_promise_to_remember_a_name(api, monkeypatch):
    def extract(data, *args):
        data["extracted"] = True
        return dict(type="query", topic="stock", item="Tea")

    monkeypatch.setattr(planner, "extract", extract)
    monkeypatch.setattr(evidence, "verify_match", lambda *a: ["kadak patti"])
    asked = api.post("/api/plan", json={"text": "how much kadak patti is left", "revision": 0})
    body = asked.json()
    assert body["kind"] == "choose", body
    assert "remember" not in " ".join(body["lines"]).casefold()


@MODEL
def test_a_delivery_with_an_unsaid_count_asks_for_it_and_takes_the_answer(api, monkeypatch):
    proposals = []

    def extract(data, *args):
        proposals.append(data["utterance"])
        data["extracted"] = True
        if data["utterance"] == "Add some oil 500 ml":
            return dict(type="receive", item="Coconut oil 500ml", qty=1, unit="bottle")
        if data["utterance"] == "Add a little oil 500 ml":
            return dict(type="product", item="Coconut oil 500ml", qty=1)
        return dict(type="query", topic="stock", item="Coconut oil 500ml")

    monkeypatch.setattr(planner, "extract", extract)
    for said, answer, qty in (
        ("Add some oil 500 ml", "4", 4),
        ("Add some oil 500 ml", "6 bottles", 6),
        ("Add a little oil 500 ml", "3", 3),
    ):
        first = api.post("/api/plan", json={"text": said, "revision": 0}).json()
        assert first["kind"] == "guide" and "token" not in first
        assert first["lines"] == ["How many units of Coconut oil 500ml arrived?"]
        reply = api.post("/api/plan", json={"text": answer, "revision": 0, "receipt": first["receipt"]})
        review = reply.raise_for_status().json()
        assert review["kind"] == "review" and review["action"] == dict(type="receive", item="oil", qty=qty)
    assert proposals == ["Add some oil 500 ml"] * 2 + ["Add a little oil 500 ml"]


@MODEL
def test_a_rejected_proposal_records_its_shape_and_check_but_no_values(api, monkeypatch):
    from app.platform import activity

    def extract(data, *args):
        data["extracted"] = True
        return dict(type="buy", item="Coconut oil 500ml", qty=7, cost=4500)

    monkeypatch.setattr(planner, "extract", extract)
    sid = api.get("/api/shop").json()["shopId"]
    reply = api.post("/api/plan", json={"text": "Bought some oil", "revision": 0})
    assert reply.json()["kind"] == "clarify"
    row = next(r for r in activity.recent(main.app.state.db, sid) if r["id"] == reply.headers["x-tinkili-event"])
    assert row["proposal"] == {"type": "buy", "fields": ["cost", "item", "qty"]}
    assert row["check"].startswith("turn.interpret:")
    assert not any(value in str(row) for value in ("Coconut", "oil", "4500", "Bought"))


@MODEL
@pytest.mark.parametrize(
    ("said", "items", "message"),
    [
        (
            "Add some oil 500 ml",
            [dict(item="Coconut oil 500ml", qty=1)],
            "Coconut oil 500ml · How many? Say a number for the bill, or say “to stock” to add a delivery.",
        ),
        ("Add 3 oil 500 ml", [dict(item="Coconut oil 500ml", qty=2)], "Please check the amount and quantity."),
    ],
)
def test_a_bill_line_with_no_count_said_names_the_product_and_asks(api, monkeypatch, said, items, message):
    def extract(data, *args):
        data["extracted"] = True
        return dict(type="sale", items=items, method="cash")

    monkeypatch.setattr(planner, "extract", extract)
    reply = api.post("/api/plan", json={"text": said, "revision": 0}).json()
    assert reply["kind"] == "clarify" and "token" not in reply
    assert reply["lines"] == [message]
