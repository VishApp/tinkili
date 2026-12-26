import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from app import main
from app.platform.auth import Principal
from app.shop.domain import IST, RuleError, money, start, view
from app.shop.transactions import execute

DAY = "2026-12-25"
DATE = datetime(2026, 12, 25, 14, 55, tzinfo=IST)
EXAMPLE = "Asha took 2 milk and 1 bread. ₹60 by UPI, rest on credit."


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("K_SERVICE", "SARVAM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "counter.sqlite"))
    monkeypatch.setattr(main, "now", lambda: DATE)
    with TestClient(main.app) as c:
        assert c.get("/api/shop").status_code == 200
        yield c


def shop(c):
    res = c.get("/api/shop")
    assert res.status_code == 200
    return res.json()


def plan(c, a, **kw):
    args = {"action": a} if isinstance(a, dict) else {"text": a}
    p = c.post("/api/plan", json={"revision": shop(c)["revision"], **args, **kw})
    assert p.status_code == 200, p.text
    return p.json()


def save(c, a, **kw):
    p = plan(c, a, **kw)
    assert p["kind"] == "review", p
    return submit(c, p)


def submit(c, p):
    result = c.post("/api/confirm", json={"token": p["token"]})
    assert result.status_code == 200, result.text
    return result.json()


def get(s, key, identifier):
    return next(p for p in s[key] if p["id"] == identifier)


def milk(s):
    return get(s, "products", "milk")


def asha(s):
    return get(s, "accounts", "asha")


def test_core_watch_preview_sale_retry_undo(client):
    initial = shop(client)
    assert initial["demo"] and not initial["voice"]
    assert milk(initial)["suggested"] == 15 and "84 sold" in milk(initial)["reason"]
    before = save(client, dict(type="watch", item="milk", enabled=True))
    assert before["buy"][0]["qty"] == 15
    p = plan(client, EXAMPLE)
    assert p["title"] == "Sale · ₹96"
    assert any("₹176" in line for line in p["lines"])
    assert shop(client) == before
    s = submit(client, p)
    assert s == submit(client, p)
    assert milk(s)["qty"] == 7 and get(s, "products", "bread")["qty"] == 5
    assert s["buy"][0]["qty"] == 17 and asha(s)["balance"] == 176
    report = s["reports"]["day"]
    assert [report[k] for k in ("sales", "revenue", "profit", "cash", "upi", "credit")] == [
        1,
        96,
        17,
        0,
        60,
        36,
    ]
    assert s["revision"] == 2
    undone = save(client, dict(type="undo"))
    for key in ["products", "accounts", "buy", "reports"]:
        assert undone[key] == before[key]
    assert undone["history"][1]["undone"]
    assert submit(client, p) == undone and not undone["canUndo"]


def test_retries_and_stale_tabs(client):
    a = plan(client, "1 milk")
    b = plan(client, "2 milk")
    assert client.post("/api/confirm", json={"token": a["token"]}).status_code == 409
    with ThreadPoolExecutor(max_workers=8) as pool:
        snapshots = list(pool.map(lambda _: submit(client, b), range(16)))
    assert all(s["revision"] == 1 and milk(s)["qty"] == 7 for s in snapshots)
    lookup = client.post("/api/plan", json={"revision": 0, "text": "bread"})
    assert lookup.status_code == 200 and lookup.json()["kind"] == "answer"
    assert client.post("/api/plan", json={"revision": 0, "text": "1 bread"}).status_code == 409


def test_session_isolation(client):
    a = plan(client, EXAMPLE)
    first = dict(client.cookies)
    client.cookies.clear()
    other = shop(client)
    assert client.post("/api/confirm", json={"token": a["token"]}).status_code == 409
    second = save(client, "1 bread")
    assert second["revision"] == 1
    client.cookies.clear()
    client.cookies.update(first)
    assert shop(client)["shopId"] != other["shopId"]
    assert submit(client, a)["reports"]["day"]["revenue"] == 96


def test_stale_day_and_timeout(client, monkeypatch):
    proposal = plan(client, "1 bread")
    monkeypatch.setattr(main, "now", lambda: DATE + timedelta(days=1))
    assert client.post("/api/confirm", json={"token": proposal["token"]}).status_code == 409
    p = plan(client, "2 milk")
    original = main.time.time()
    monkeypatch.setattr(main.time, "time", lambda: original + 610)
    assert client.post("/api/confirm", json={"token": p["token"]}).status_code == 409
    assert shop(client)["revision"] == 0


def test_draft_change_and_merge(client):
    d = plan(client, "2 milk, 1 bread")["action"]
    p = plan(client, "make that 3 milk", draft=d)
    assert p["action"]["items"] == [{"item": "milk", "qty": 3}, {"item": "bread", "qty": 1}]
    merged = plan(client, "1 bread", draft=p["action"])
    assert merged["title"] == "Sale · ₹164"
    assert shop(client)["revision"] == 0
    assert plan(client, EXAMPLE, draft={**d, "customer": "Meena"})["kind"] == "clarify"


HINGLISH = "Asha ne 2 milk packets aur ek bread liya, 60 rupaye UPI se diye, baaki udhaar likh do."


def test_repeating_an_unsaved_order_cannot_double_the_bill(client):
    before = shop(client)
    first = plan(client, HINGLISH)
    again = plan(client, EXAMPLE, draft={**first["action"], "customer": "Asha"})
    assert again["kind"] == "choice" and "token" not in again
    assert again["lines"] == ["Keep this bill · ₹96", "Add the items again · ₹192"]
    assert shop(client) == before
    keep = plan(client, again["choices"][0])
    assert keep["title"] == "Sale · ₹96"
    assert client.post("/api/confirm", json={"token": first["token"]}).status_code == 409
    saved = submit(client, keep)
    assert submit(client, keep) == saved
    assert saved["reports"]["day"]["sales"] == 1 and asha(saved)["balance"] == 176
    assert milk(saved)["qty"] == 7


def test_corrected_split_order_is_not_appended(client):
    first = plan(client, HINGLISH)["action"]
    corrected = HINGLISH.replace("ek bread", "2 bread").replace("60 rupaye", "80 rupaye")
    change = plan(client, corrected, draft=first)
    assert change["kind"] == "choice" and "token" not in change
    assert change["lines"] == ["Keep this bill · ₹96", "Use revised bill · ₹136"]
    new = plan(client, change["choices"][1])
    assert new["title"] == "Sale · ₹136" and "UPI · ₹80" in new["lines"]
    assert "Credit · ₹56" in new["lines"] and shop(client)["revision"] == 0
    assert plan(client, "1 bread", draft=first)["title"] == "Sale · ₹136"
    assert plan(client, "make that 3 milk", draft=first)["title"] == "Sale · ₹124"


@pytest.mark.parametrize("choice", [0, 1])
def test_open_bill_payment_or_old_credit(client, choice):
    draft = plan(client, HINGLISH)["action"]
    question = plan(client, "Asha ne 80 UPI se diye", draft={**draft, "customer": "Asha"})
    assert question["kind"] == "choice" and "token" not in question
    assert shop(client)["revision"] == 0
    review = plan(client, question["choices"][choice])
    assert review["kind"] == "review" and shop(client)["revision"] == 0
    s = submit(client, review)
    report = s["reports"]["day"]
    if choice == 0:
        assert (report["revenue"], report["upi"], report["credit"]) == (96, 80, 16)
        assert asha(s)["balance"] == 156 and report["collected"] == 0
    else:
        assert report["revenue"] == 0 and report["collected"] == 80
        assert asha(s)["balance"] == 60 and milk(s)["qty"] == 9


def test_saved_customer_name_and_id_refer_to_the_same_bill(client):
    s = save(client, "Meena took 1 bread on credit")
    meena = next(a for a in s["accounts"] if a["name"] == "Meena")
    assert meena["id"] != "meena"
    first = plan(client, EXAMPLE.replace("Asha", "Meena"))["action"]
    draft = {**first, "customer": "Meena"}
    assert plan(client, "Meena paid 20 by UPI", draft=draft)["kind"] == "choice"
    repeat = plan(client, EXAMPLE.replace("Asha", "Meena"), draft=draft)
    assert repeat["title"] == "Same items again?"
    assert plan(client, "Meena took 1 bread", draft=draft)["title"] == "Sale · ₹136"


def test_explicit_full_payment_removes_stale_partial_and_due_date(client):
    draft = {**plan(client, EXAMPLE)["action"], "due": "2026-12-26"}
    choice = plan(client, "Asha took 2 milk and 1 bread by UPI", draft=draft)
    assert choice["title"] == "Which bill is right?"
    updated = choice["choices"][1]
    assert "paid" not in updated and "due" not in updated
    new = plan(client, updated)
    assert "UPI · ₹96" in new["lines"]
    assert asha(submit(client, new))["balance"] == 140


def test_explicit_additions_are_not_replacements(client):
    draft = plan(client, "2 milk")["action"]
    assert plan(client, "Add 1 milk", draft=draft)["title"] == "Sale · ₹84"
    assert plan(client, "Please add 1 milk and 1 bread", draft=draft)["title"] == "Sale · ₹124"
    assert plan(client, "2 milk", draft=draft)["kind"] == "choice"


def test_credit_request_and_matching_credit_sale(client):
    req = save(client, dict(type="credit_request", customer="Asha", amount=56))
    assert asha(req)["balance"] == 140 and req["creditRequests"][0]["amount"] == 56
    sale = {
        "type": "sale",
        "customer": "Asha",
        "method": "credit",
        "items": [{"item": "milk", "qty": 1}],
    }
    s = save(client, sale)
    assert len(s["creditRequests"]) == 1
    sale["items"][0]["qty"] = 2
    p = plan(client, sale)
    assert "Close the matching" in " ".join(p["lines"])
    s = submit(client, p)
    assert s["creditRequests"] == [] and asha(s)["balance"] == 224
    s = save(client, {"type": "undo"})
    assert s["creditRequests"]
    s = save(client, {"type": "resolve_credit", "customer": "Asha"})
    assert s["creditRequests"] == [] and asha(s)["balance"] == 168


def test_promises_collection_and_supplier(client):
    s = save(client, dict(type="promise", customer="Asha", due="2027-01-01"))
    assert asha(s)["due"] == "2026-12-27" and asha(s)["balance"] == 140
    s = save(
        client,
        dict(
            type="sale", customer="Asha", due=DAY, method="credit", items=[dict(item="milk", qty=1)]
        ),
    )
    assert any(i["id"] == "asha" and i["kind"] == "unpaid" for i in s["insights"])
    s = save(client, "Asha paid ₹60 by UPI")
    assert asha(s)["balance"] == 108
    assert s["reports"]["day"]["revenue"] == 28 and s["reports"]["day"]["collected"] == 60
    s = save(
        client,
        dict(
            type="receive",
            item="bread",
            qty=5,
            cost=20,
            paid=40,
            supplier="Ravi",
            expiry="2026-12-30",
        ),
    )
    assert get(s, "accounts", "ravi")["balance"] == 510
    s = save(client, dict(type="payment", supplier="Ravi", amount=510))
    assert get(s, "accounts", "ravi")["balance"] == 0 and s["reports"]["day"]["collected"] == 60


def test_fefo_historical_gross_margin_and_expiration(client, monkeypatch):
    s = save(client, dict(type="receive", item="milk", qty=3, cost=24, expiry=DAY))
    assert milk(s)["qty"] == 12
    s = save(client, "2 milk")
    assert s["reports"]["day"]["profit"] == 8
    assert milk(s)["qty"] == 10
    s = save(client, dict(type="product", item="milk", price=34, cost=22))
    assert s["reports"]["day"]["profit"] == 8
    monkeypatch.setattr(main, "now", lambda: DATE + timedelta(days=1))
    assert milk(shop(client))["expired"] == 1 and milk(shop(client))["qty"] == 9
    assert plan(client, "10 milk")["kind"] == "clarify"
    s = save(client, "1 milk")
    assert s["reports"]["day"]["profit"] == 9
    assert s["reports"]["week"]["revenue"] > s["reports"]["day"]["revenue"]


def test_stockout_watch_and_replenishment(client):
    save(client, dict(type="watch", item="milk", enabled=True))
    s = save(client, "9 milk")
    assert s["buy"][0]["qty"] == 24
    s = save(client, dict(type="receive", item="milk", qty=6))
    assert s["buy"][0]["qty"] == 18
    s = save(client, dict(type="receive", item="milk", qty=20))
    assert milk(s)["watch"] and not s["buy"]
    s = save(client, dict(type="buy", item="milk", qty=8))
    assert not milk(s)["watch"]
    s = save(client, dict(type="receive", item="milk", qty=5))
    assert s["buy"][0]["qty"] == 3


def test_new_item_alias_barcode_missing_cost_and_paise(client):
    a = dict(
        type="product",
        name="Salt 1kg",
        barcode="01239",
        aliases=["fine salt"],
        qty=5,
        price=11.15,
        shelf="S2",
    )
    save(client, a)
    assert plan(client, {**a, "name": "New salt"})["kind"] == "clarify"
    s = save(
        client, dict(type="sale", items=[dict(item="01239", qty=1), dict(item="fine salt", qty=2)])
    )
    assert s["products"][-1]["qty"] == 2
    assert s["reports"]["day"]["revenue"] == 33.45 and not s["reports"]["day"]["profitKnown"]
    assert all(p["name"] != "Salt 1kg" for p in s["reports"]["week"]["slow"])
    s = save(client, dict(type="product", item="fine salt", qty=0, price=16.99, shelf="B3"))
    assert s["products"][-1]["qty"] == 0 and s["products"][-1]["shelf"] == "B3"
    assert s["reports"]["day"]["revenue"] == 33.45


def test_requests_and_slow_are_distinct(client):
    s = save(client, dict(type="request", name="Coconut oil 1L"))
    assert s["requests"][0]["count"] == 6
    assert any(
        i["id"] == "oil" and i["kind"] == "slow" and "₹540" in i["reason"] for i in s["insights"]
    )
    assert get(s, "products", "oil")["qty"] == 6
    assert s["reports"]["day"]["revenue"] == 0
    assert (
        plan(client, dict(type="sale", items=[dict(item="Coconut oil 1L", qty=1)]))["kind"]
        == "clarify"
    )


@pytest.mark.parametrize(
    "a",
    [
        {"type": "sale", "items": []},
        {"type": "sale", "items": [{"item": "milk", "qty": 1, "price": 0}]},
        {"type": "sale", "items": [{"item": "milk", "qty": False}]},
        {"type": "sale", "items": [{"item": "milk", "qty": 1}, {"item": "tea", "qty": 500}]},
        {"type": "sale", "items": [{"item": "milk", "qty": 3}], "method": "credit"},
        {"type": "sale", "items": [{"item": "milk", "qty": 1}], "paid": 29},
        {"type": "sale", "items": [{"item": "milk", "qty": 1}], "method": "cash", "paid": 0},
        {"type": "product", "name": "milk", "price": 12},
        {"type": "product", "item": "milk", "aliases": ["bread"]},
        {"type": "product", "item": "milk", "price": 0.001},
        {"type": "product", "item": "milk", "qty": -2},
        {"type": "product", "item": "milk", "name": " "},
        {"type": "receive", "item": "milk", "qty": 4, "expiry": "2026-02-29"},
        {"type": "receive", "item": "milk", "qty": 5, "expiry": "2020-01-01"},
        {"type": "receive", "item": "milk", "qty": 1, "paid": 0},
        {"type": "payment", "customer": "Asha", "amount": 141},
        {"type": "payment", "customer": "Asha", "amount": False},
        {"type": "payment", "supplier": "Ravi", "customer": "Asha", "amount": 20},
        {"type": "payment", "customer": "Missing", "amount": 1},
        {"type": "undo"},
        {"type": "delete_shop"},
        {"type": "watch", "enabled": "true", "item": "milk"},
        {"type": ["sale"]},
        {"type": "query", "period": {}},
        {"type": "credit_request", "customer": "a", "amount": "1e-5000000"},
    ],
)
def test_invalid_input_never_writes(client, a):
    before = shop(client)
    assert plan(client, a)["kind"] == "clarify"
    assert before == shop(client)


@pytest.mark.parametrize(
    "topic",
    "stock price expiry revenue profit top slow requests restock list credit today help".split(),
)
def test_question_is_read_only(client, topic):
    p = plan(client, dict(type="query", topic=topic, period="week"))
    assert p["kind"] == "answer" and p["lines"] and "token" not in p
    assert shop(client)["revision"] == 0


def test_owner_empty_shop_and_demo_reset(client):
    save(client, EXAMPLE)
    s = save(client, dict(type="reset"))
    assert milk(s)["qty"] == 9 and s["revision"] == 2 and not s["canUndo"]
    main.app.dependency_overrides[main.auth.identify] = lambda: Principal(
        "u", "owner-x", False, "owner", "127.0.0.1"
    )
    try:
        s = shop(client)
        assert not s["demo"] and not s["products"] and not s["accounts"]
        assert plan(client, dict(type="reset"))["kind"] == "clarify"
        save(client, dict(type="product", name="Chai", price=20, qty=4))
        assert save(client, "2 Chai")["reports"]["day"]["revenue"] == 40
    finally:
        main.app.dependency_overrides.clear()


def test_privacy_size_and_network_guards(client, monkeypatch):
    assert client.get("/healthz").json() == {"ok": True}
    assert client.get("/api/shop").headers["cache-control"] == "no-store"
    assert client.get("/api/shop", headers={"Origin": "https://wrong.test"}).status_code == 403
    assert (
        client.post(
            "/api/plan", json={"text": "2 milk", "shop_id": "another", "revision": 0}
        ).status_code
        == 422
    )
    assert client.post("/api/plan", json={"text": "a" * 33000}).status_code == 413
    assert (
        client.post(
            "/api/plan", content=b'{"revision":NaN}', headers={"content-type": "application/json"}
        ).status_code
        == 400
    )
    assert client.post("/api/plan", content=b"{}").status_code == 415
    assert client.post("/api/voice", files={"audio": ("x.wav", b"abc")}).status_code == 503
    monkeypatch.setenv("SARVAM_API_KEY", "test-secret")
    assert "test-secret" not in json.dumps(shop(client))
    assert "test-secret" not in client.get("/api/config").text
    assert client.post("/api/voice", files={"audio": ("x.wav", b"abc")}).status_code == 422
    assert (
        client.post("/api/voice", files={"audio": ("x.wav", b"x" * 1_010_000)}).status_code == 413
    )


@settings(max_examples=70, deadline=None)
@given(st.integers(1, 9), st.integers(0, 6), st.integers(0, 100))
def test_financial_conservation(n, m, ratio):
    s = start(True, DAY)
    value = n * 28 + m * 40
    paid = (value * ratio) // 100
    lines = [{"item": "milk", "qty": n}]
    if m:
        lines.append({"item": "bread", "qty": m})
    execute(s, dict(type="sale", items=lines, paid=paid, customer="Asha", method="upi"), DAY, True)
    r = view(s, DAY)["reports"]["day"]
    assert r["revenue"] == value == r["upi"] + r["credit"]
    assert r["profit"] == n * 3 + m * 11
    assert s["accounts"]["asha"]["balance"] == 14000 + (value - paid) * 100


@pytest.mark.parametrize(
    "x",
    [
        0,
        -1,
        False,
        "0.1",
        "1e-500000",
        "12.000000000000000000001",
        0.011,
        1e-12,
        {},
        None,
        float("nan"),
        float("inf"),
    ],
)
def test_paise(x):
    with pytest.raises(RuleError):
        money(x)


@pytest.mark.parametrize("code", sorted(main.language.LABELS))
def test_displayed_shortcuts_without_remote_calls(client, code):
    milk_label, bread_label, eggs_label, price, *_ = main.language.LABELS[code]
    p = plan(client, f"2 {milk_label}, 1 {bread_label}", lang=code + "-IN")
    assert p["kind"] == "review" and p["title"] == "Sale · ₹96"
    assert p["action"]["items"] == [{"item": "milk", "qty": 2}, {"item": "bread", "qty": 1}]
    p = plan(client, f"{milk_label} {price}", lang=code + "-IN")
    assert p["kind"] == "answer" and "₹28" in p["lines"][0] and len(p["lines"]) == 1
    assert shop(client)["revision"] == 0


@pytest.mark.parametrize(
    "raw",
    [
        '{"text":"1 milk","text":"2 milk","revision":0}',
        '{"revision":0,"action":{"type":"payment","customer":"Asha","amount":1e-100}}',
        '{"revision":0,"action":{"type":"payment","customer":"Asha","amount":0.9999999999999999999}}',
    ],
)
def test_lossy_values_rejected(client, raw):
    assert (
        client.post(
            "/api/plan", content=raw, headers={"content-type": "application/json"}
        ).status_code
        == 400
    )


def test_real_firestore_snapshot_path(client, monkeypatch):
    import os
    import re
    from uuid import uuid4

    from google.auth.credentials import AnonymousCredentials
    from google.cloud import firestore

    host = os.environ.get("TINKILI_TEST_EMULATOR")
    if not host:
        pytest.skip("Set TINKILI_TEST_EMULATOR to run the integrated Firestore flow.")
    assert re.fullmatch(r"127\.0\.0\.1:\d+", host)
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", host)
    monkeypatch.setattr(main.store, "SHOPS", "checkout_" + uuid4().hex)
    with closing(
        firestore.Client(project="demo-tinkili", credentials=AnonymousCredentials())
    ) as db:
        monkeypatch.setattr(main.app.state, "db", main.store.FirestoreStore(db))
        save(client, dict(type="watch", item="milk", enabled=True))
        p = plan(client, EXAMPLE)
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _: submit(client, p), range(3)))
        assert all(
            s["revision"] == 2 and asha(s)["balance"] == 176 and s["buy"][0]["qty"] == 17
            for s in results
        )
        assert milk(save(client, dict(type="undo")))["qty"] == 9


def stock_requested_pack(client, qty=4, **kw):
    s = save(
        client, dict(type="product", name="Coconut oil 1L", price=210, cost=180, qty=qty, **kw)
    )
    return s["requests"][0]["item"]


def preview_update(client, item, lang="en", **kw):
    data = {"revision": shop(client)["revision"], "item": item, "lang": lang, **kw}
    return client.post("/api/pickup-preview", json=data)


def test_pickup_tracks_only_confirmed_sales_and_undo(client):
    assert not shop(client)["requests"][0]["item"]
    assert preview_update(client, "oil").status_code == 422
    item = stock_requested_pack(client)
    before = shop(client)
    assert before["requests"][0]["count"] == 5
    assert not any(i["kind"] == "demand" for i in before["insights"])
    assert preview_update(client, item, revision=0).status_code == 409
    text = preview_update(client, item, "hinglish").json()["text"]
    assert text.startswith("Coconut oil 1L · ₹210\n") and "Reply" in text
    assert not any(private in text for private in ("Asha", "180", "request", "500ml"))
    assert shop(client) == before
    pickup = dict(type="pickup", item=item, qty=2, method="upi")
    assert plan(client, pickup)["kind"] == "clarify"
    shared = dict(type="shared", item=item)
    s = save(client, shared)
    assert s["requests"][0]["sharedOn"] == DAY
    assert plan(client, shared)["kind"] == "clarify"
    assert s["reports"] == before["reports"] and s["products"] == before["products"]
    s = save(client, dict(type="sale", items=[dict(item=item, qty=1)]))
    assert s["reports"]["day"]["pickupRevenue"] == 0
    p = plan(client, pickup)
    assert p["title"] == "Pickup sale · ₹420" and shop(client) == s
    after = submit(client, p)
    assert submit(client, p) == after
    report = after["reports"]["day"]
    assert [
        report[k] for k in ("sales", "revenue", "upi", "cash", "pickups", "pickupRevenue", "profit")
    ] == [2, 630, 420, 210, 1, 420, 90]
    assert after["reports"]["week"]["pickupRevenue"] == 420
    assert get(after, "products", item)["qty"] == 1
    assert get(after, "products", "oil")["qty"] == 6
    assert "₹420" in plan(client, "Show pickup sales this week")["lines"][0]
    undone = save(client, dict(type="undo"))
    for key in ["reports", "requests", "products", "accounts"]:
        assert undone[key] == s[key]
    assert submit(client, p) == undone


def test_pickup_gate_stock_price_and_wrong_item(client):
    item = stock_requested_pack(client, qty=1)
    assert "Ready to share" in str(plan(client, "What can I share?")["lines"])
    save(client, dict(type="shared", item=item))
    pickup = dict(type="pickup", item=item, method="cash", qty=1)
    for change in (
        dict(item="oil"),
        dict(qty=0),
        dict(qty=2),
        dict(method="credit"),
        dict(price=1),
    ):
        assert plan(client, {**pickup, **change})["kind"] == "clarify"
    sold = save(client, pickup)
    assert sold["requests"][0]["sharedOn"] is None
    assert preview_update(client, item).status_code == 422
    assert plan(client, pickup)["kind"] == "clarify"
    save(client, dict(type="receive", item=item, qty=1))
    assert plan(client, pickup)["kind"] == "clarify"
    save(client, dict(type="shared", item=item))
    save(client, dict(type="product", item=item, price=220))
    assert plan(client, pickup)["kind"] == "clarify"
    assert "₹220" in preview_update(client, item).json()["text"]
    save(client, dict(type="product", item=item, name="Coconut oil 750ml"))
    assert preview_update(client, item).status_code == 422


def test_pickup_no_expired_stock_or_old_campaign(client, monkeypatch):
    item = stock_requested_pack(client, expiry=DAY)
    save(client, dict(type="shared", item=item))
    monkeypatch.setattr(main, "now", lambda: DATE + timedelta(days=1))
    assert preview_update(client, item).status_code == 422
    save(client, dict(type="receive", item=item, qty=2))
    assert not shop(client)["requests"][0]["sharedOn"]
    save(client, dict(type="shared", item=item))
    monkeypatch.setattr(main, "now", lambda: DATE + timedelta(days=7))
    assert shop(client)["requests"][0]["count"] == 0
    assert shop(client)["requests"][0]["sharedOn"]
    monkeypatch.setattr(main, "now", lambda: DATE + timedelta(days=8))
    assert not shop(client)["requests"]
    assert preview_update(client, item).status_code == 422
    assert plan(client, dict(type="pickup", item=item, qty=1, method="cash"))["kind"] == "clarify"


def test_pickup_preview_never_sends_shop_details_or_accepts_arbitrary_copy(client):
    item = stock_requested_pack(client)
    assert preview_update(client, item, "ml").status_code == 422
    assert preview_update(client, item, "bad").status_code == 422
    assert preview_update(client, item, text="untrusted").status_code == 422
    assert preview_update(client, item, "en").json()["text"].startswith("Coconut oil 1L · ₹210\n")


def test_requested_aliases_link_to_one_pack_and_unit_changes_end_offer(client):
    save(client, dict(type="request", name="Milk 500ml"))
    s = save(client, dict(type="request", name="blue milk"))
    rows = [r for r in s["requests"] if r["item"] == "milk"]
    assert len(rows) == 1 and rows[0]["count"] == 2
    assert "₹28 / pack" in preview_update(client, "milk").json()["text"]
    save(client, dict(type="shared", item="milk"))
    save(client, dict(type="product", item="milk", unit="1L"))
    assert plan(client, dict(type="pickup", item="milk", method="upi", qty=1))["kind"] == "clarify"
    assert "₹28 / 1L" in preview_update(client, "milk").json()["text"]
