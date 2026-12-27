import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.assistant import learning
from app.platform import store, usage

SHOP = "demo-" + "1" * 64
OTHER = "owner-" + "2" * 64
QUESTION = "ഇന്ന് എത്ര പാൽ വിറ്റു?"
SECRET = "unit-test-only"
ACTOR = "op-1234567890ab"
RECIPE = {"type": "query", "topic": "units", "item": "പാൽ", "period": "day"}


@pytest.fixture(params=["sqlite", "firestore"])
def db(request, monkeypatch, tmp_path):
    if request.param == "sqlite":
        return store.SQLiteStore(tmp_path / "reports.sqlite3")
    host = os.environ.get("TINKILI_TEST_EMULATOR")
    if not host:
        pytest.skip("Run with the local Firestore emulator.")
    assert re.fullmatch(r"127\.0\.0\.1:\d+", host)
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", host)
    monkeypatch.setattr(store, "LIMITS", "limits_" + uuid4().hex)
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import firestore

    client = firestore.Client(project="demo-tinkili", credentials=AnonymousCredentials())
    request.addfinalizer(client.close)
    return store.FirestoreStore(client)


def suggest(db, question=QUESTION, recipe=RECIPE, shop=SHOP):
    return learning.suggest(db, shop, question, SECRET, recipe, "ml-IN")


def stored(db, shop=SHOP):
    return db._atomic(store.LIMITS, ["learn-" + shop], lambda rows: (rows, rows[0]))


def test_requires_approval_and_never_shares_rules_or_answers(db):
    rule = suggest(db)
    assert rule == suggest(db, "  ഇന്ന്   എത്ര പാൽ വിറ്റു! ")
    assert learning.lookup(db, SHOP, QUESTION, SECRET) is None
    assert not learning.approve(db, OTHER, rule)
    assert learning.approve(db, SHOP, rule)
    assert learning.lookup(db, SHOP, QUESTION, SECRET) == RECIPE
    assert learning.lookup(db, SHOP, QUESTION, "rotated") == RECIPE
    assert learning.lookup(db, SHOP, QUESTION.replace("പാൽ", "അരി"), SECRET) is None
    assert learning.lookup(db, OTHER, QUESTION, SECRET) is None
    assert suggest(db, shop=OTHER) != rule
    first, other = stored(db)["content"], stored(db, OTHER)["content"]
    assert json.loads(first)[0]["fingerprint"] != json.loads(other)[0]["fingerprint"]
    assert QUESTION not in json.dumps(json.loads(first), ensure_ascii=False)
    assert SECRET not in first
    view = learning.list_rules(db, SHOP)
    public = view["rules"][0]
    assert public["actor"] == "merchant" and public["status"] == "approved"
    assert public["seen"] == 2 and public["hasItem"] and public["lang"] == "ml"
    assert not any(
        field in json.dumps(view, ensure_ascii=False)
        for field in (QUESTION, "പാൽ", "fingerprint", SECRET, SHOP, "recipe")
    )
    assert usage.report(db, 30)["totals"]["calls"] == 0


def test_operator_review_disable_and_delete(db):
    rule = suggest(db)
    assert not learning.approve(db, SHOP, "bad")
    with pytest.raises(HTTPException) as exc:
        learning.moderate(db, OTHER, rule, "approved", ACTOR)
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc:
        learning.moderate(db, SHOP, rule, "approved", ACTOR, "stock")
    assert exc.value.status_code == 422
    result = learning.moderate(db, SHOP, rule, "approved", ACTOR)
    assert result["rules"][0]["actor"] == ACTOR
    assert learning.lookup(db, SHOP, QUESTION, SECRET) == RECIPE
    learning.moderate(db, SHOP, rule, "disabled", ACTOR)
    assert learning.lookup(db, SHOP, QUESTION, SECRET) is None
    assert not learning.approve(db, SHOP, rule)
    assert suggest(db) is None
    learning.moderate(db, SHOP, rule, "approved", ACTOR)
    assert learning.lookup(db, SHOP, QUESTION, SECRET) == RECIPE
    assert learning.moderate(db, SHOP, rule, "removed", ACTOR)["rules"] == []
    assert learning.lookup(db, SHOP, QUESTION, SECRET) is None
    assert suggest(db) != rule
    assert not learning.approve(db, SHOP, rule)


def test_safe_correction_uses_current_period_without_inventing_product(db):
    recipe = dict(type="query", topic="revenue", period="month", days=14, view="compare")
    rule = suggest(db, "Sales?", recipe)
    assert suggest(db, "  SALES ", {**recipe, "topic": "profit"}) is None
    assert learning.list_rules(db, SHOP)["rules"][0]["view"] == "compare"
    for action, actor, topic in (
        ("approved", "admin@example.com", None),
        ("approved", ACTOR, "sale"),
        ("approved", ACTOR, "units"),
        ("published", ACTOR, None),
        ("disabled", ACTOR, "credit"),
    ):
        with pytest.raises(HTTPException) as exc:
            learning.moderate(db, SHOP, rule, action, actor, topic)
        assert exc.value.status_code == 422
    data = learning.moderate(db, SHOP, rule, "approved", ACTOR, "profit")
    assert data["rules"][0]["topic"] == "profit" and data["rules"][0]["view"] == "auto"
    assert learning.lookup(db, SHOP, "SALES", SECRET) == {
        "type": "query",
        "topic": "profit",
        "period": "month",
        "days": 14,
    }


def test_mutations_personal_data_and_unscoped_replays_are_rejected(db):
    for candidate in (
        {"type": "sale", "items": []},
        {"type": "clarify"},
        {"type": "query", "topic": "confirm"},
        {"type": "query", "topic": "units"},
        {**RECIPE, "period": "forever"},
        {**RECIPE, "view": "custom"},
        {**RECIPE, "customer": "Asha"},
        {**RECIPE, "answer": "₹1"},
        {**RECIPE, "item": "Milk packet"},
        {**RECIPE, "item": "name@example.com"},
        {**RECIPE, "days": True},
        {**RECIPE, "days": 31},
        {**RECIPE, "topic": ["units"]},
    ):
        assert suggest(db, recipe=candidate) is None
    assert learning.suggest(db, SHOP, QUESTION, "", RECIPE, "ml") is None
    assert suggest(db, " ?!") is None
    assert stored(db) is None
    with pytest.raises(HTTPException) as exc:
        learning.list_rules(db, "owner-not-validated")
    assert exc.value.status_code == 422


def test_concurrent_suggestions_do_not_replace_curated_rules(db, monkeypatch):
    monkeypatch.setattr(learning, "LIMIT", 2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(lambda _: suggest(db), range(2))
    assert first == second and learning.list_rules(db, SHOP)["rules"][0]["seen"] == 2
    assert learning.approve(db, SHOP, first)
    old = suggest(db, "Another")
    new = suggest(db, "Third")
    assert new and old != new and not learning.approve(db, SHOP, old)
    learning.moderate(db, SHOP, new, "disabled", ACTOR)
    assert suggest(db, "Fourth") is None
    assert learning.lookup(db, SHOP, QUESTION, SECRET) == RECIPE
    assert len(learning.list_rules(db, SHOP)["rules"]) == 2


def test_expiry_is_per_rule_and_does_not_extend_on_use(db, monkeypatch):
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    rule = suggest(db)
    now += timedelta(days=29)
    assert suggest(db) == rule
    assert learning.approve(db, SHOP, rule)
    other = suggest(db, "Different")
    now += timedelta(days=1)
    assert learning.lookup(db, SHOP, QUESTION, SECRET) is None
    assert [r["id"] for r in learning.list_rules(db, SHOP)["rules"]] == [other]
    assert len(json.loads(stored(db)["content"])) == 1
    now += timedelta(days=29)
    assert stored(db) is None
