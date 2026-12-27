import json
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant import sarvam
from app.assistant.schemas import ReportContext
from app.reports import balances
from app.shop import domain, transactions

DAY = "2026-12-26"


@pytest.fixture
def shop():
    return domain.start(True, DAY)


def context(shop, scope="customer"):
    return balances.report(shop, {"scope": scope}, "en")["context"]


def ask(shop, text, ctx=None, lang="en"):
    before = deepcopy(shop)
    result = balances.follow_up(text, ctx, shop, lang)
    assert result is not None, text
    assert shop == before and "token" not in result and "action" not in result
    assert result["tab"] == "credit"
    for key in ("readout", "context"):
        public = json.dumps(result.get(key), ensure_ascii=False)
        assert not any(v in public for v in ("Asha", "Ravi", "Raj", "₹", "2026-12-28"))
    return result


@pytest.mark.parametrize(
    ("lang", "questions"),
    [
        (
            "en-IN",
            [
                "What was their name?",
                "What are their names?",
                "How much?",
                "When is it due?",
                "What about the first one?",
            ],
        ),
        (
            "ml",
            [
                "അവരുടെ പേര് എന്തായിരുന്നു?",
                "അവരുടെ പേരുകൾ എന്തൊക്കെയാണ്?",
                "എത്ര രൂപയാണ് ബാക്കി?",
                "അവസാന തീയതി എന്നാണ്?",
                "ആദ്യത്തെ ആളുടെ കാര്യം?",
            ],
        ),
        (
            "hi",
            ["उसका नाम क्या था?", "उनके नाम क्या हैं?", "कितना बाकी है?", "कब देना है?", "पहले वाले का क्या?"],
        ),
    ],
)
def test_context_keeps_references_local_and_ledger_read_only(shop, lang, questions):
    ctx = context(shop)
    assert ctx == {"kind": "credit", "revision": 0, "scope": "customer", "period": "day"}
    for text, expected in zip(
        questions, ("Asha", "Asha", "₹140", "2026-12-28", "₹140"), strict=True
    ):
        answer = ask(shop, text, ctx, lang)
        assert answer["kind"] == "answer" and expected in " ".join(answer["lines"])
        assert answer["privateSummary"] and sarvam.matches_script(answer["readout"], lang)
        assert "Ravi" not in str(answer) and "asha" not in str(answer["context"]).lower()
        ctx = answer["context"]
        assert len(ctx["account"]) == 32 and ctx["scope"] == "customer"


def test_named_scopes_and_pending_requests_never_get_netted_or_crossed(shop):
    shop["creditRequests"]["n"] = dict(name="Nita", amount=3425, date=DAY)
    explicit = balances.report(shop, {"supplier": "Ravi"}, "en")
    assert explicit["privateSummary"] and "Ravi" not in explicit["readout"]
    assert "ravi" not in json.dumps(explicit["context"]).lower()
    supplier = ask(shop, "How much?", explicit["context"])
    assert supplier["lines"] == ["Ravi · ₹450"]
    pending = ask(shop, "How much?", context(shop, "pending"))
    assert pending["lines"] == ["Nita · ₹34.25"] and "account" not in pending["context"]
    assert "request" in ask(shop, "When is it due?", pending["context"])["readout"]
    all_scopes = balances.report(shop, {}, "en")["context"]
    assert ask(shop, "What was their name?", all_scopes)["kind"] == "clarify"
    assert "₹" not in str(ask(shop, "What are their names?", all_scopes)["lines"])


def test_singular_is_ambiguous_until_an_ordinal_is_chosen(shop):
    shop["accounts"]["other"] = dict(
        id="other", name="Raj", balance=4900, kind="customer", due=None, promise=None
    )
    ctx = context(shop)
    for text in (
        "What was their name?",
        "How much?",
        "When is it due?",
        "What is their name and how much do they owe?",
    ):
        clarification = ask(shop, text, ctx)
        assert clarification["kind"] == "clarify"
        assert "₹" not in str(clarification) and "Ravi" not in str(clarification)
        assert clarification["privateSummary"] and "position" in clarification["readout"]
    listed = ask(shop, "What are their names?", ctx)
    assert listed["lines"] == ["1. Asha", "2. Raj"]
    assert "account" not in listed["context"]
    assert ask(shop, "third one", ctx)["kind"] == "clarify"
    for text in ("what about the second one", "number 2", "2nd", "രണ്ടാമത്തെ ആൾ", "दूसरे वाले"):
        selected = ask(shop, text, listed["context"])
        assert "Raj" in str(selected["lines"]) and "Asha" not in str(selected)
        assert ask(shop, "How much?", selected["context"])["lines"] == ["Raj · ₹49"]
        assert "No due date" in ask(shop, "When is it due?", selected["context"])["readout"]


def test_stale_positions_do_not_silently_point_at_the_next_person(shop):
    previous = context(shop)
    selected = ask(shop, "first one", previous)["context"]
    transactions.execute(shop, {"type": "payment", "customer": "Asha", "amount": 140}, DAY, False)
    shop["accounts"]["r"] = dict(
        id="r", name="Raj", balance=5200, kind="customer", due=None, promise=None
    )
    shop["revision"] += 1
    for ctx in (previous, selected):
        for text in ("What about the first one?", "How much?", "What was their name?"):
            retry = ask(shop, text, ctx)
            assert retry["kind"] == "clarify" and "changed" in retry["readout"]
            assert "₹" not in str(retry)
    latest = ask(shop, "What are their names?", previous)
    assert latest["lines"] == ["1. Raj"] and latest["context"]["revision"] == 1
    assert ask(shop, "How much?", latest["context"])["lines"] == ["Raj · ₹52"]


def test_bad_reference_and_wrong_scope_never_fall_back_to_all_contacts(shop):
    selected = ask(shop, "first", context(shop))["context"]
    for bad in ({**selected, "account": "a" * 32}, {**selected, "scope": "supplier"}):
        result = ask(shop, "How much?", bad)
        assert result["kind"] == "clarify" and "₹" not in str(result)
        assert not any(k in str(result) for k in ("Asha", "Ravi"))


def test_full_name_and_unknown_name_never_match_only_one_part(shop):
    shop["accounts"]["asha"].pop("aliases", None)
    for text in (
        "How much does Asha Kumar owe me?",
        "Asha and Raj owe me how much?",
        "ആശയുടെ കടം എത്ര?",
        "How much do I owe Asha?",
        "How much does Ravi owe me?",
        "What is their name and how much do they owe?",
    ):
        answer = ask(shop, text)
        assert answer["kind"] == "clarify" and "₹" not in str(answer)
        assert not any(k in str(answer) for k in ("Asha", "Ravi"))
    shop["accounts"]["r"] = dict(
        id="r", name="Asha Kumar", balance=2925, kind="customer", due=None, promise=None
    )
    assert ask(shop, "How much does Asha Kumar owe me?")["lines"] == ["Asha Kumar · ₹29.25"]
    shop["accounts"]["r"]["name"] = "ആശ"
    assert ask(shop, "ആശയുടെ കടം എത്ര?")["lines"] == ["ആശ · ₹29.25"]
    combined = ask(shop, "What is their name and how much do they owe?", context(shop))
    assert combined["kind"] == "clarify"


def test_registered_script_alias_must_refer_to_a_single_account(shop):
    assert ask(shop, "ആശയുടെ കടം എത്ര?")["lines"] == ["Asha · ₹140"]
    shop["accounts"]["r"] = dict(
        id="r", name="ആശ", balance=2925, kind="customer", due=None, promise=None
    )
    result = ask(shop, "ആശയുടെ കടം എത്ര?")
    assert result["kind"] == "clarify" and "₹" not in str(result)
    with pytest.raises(domain.RuleError):
        domain.account(shop, "customer", "ആശ", create=True)


def test_due_and_promised_payment_are_not_interchangeable(shop):
    shop["accounts"]["asha"]["promise"] = "2026-12-31"
    result = ask(shop, "When is it due?", context(shop))
    assert result["lines"] == ["Asha · 2026-12-28", "Promised payment · 2026-12-31"]
    assert "2026" not in result["readout"]


@pytest.mark.parametrize(
    "text",
    [
        "2 milk",
        "Asha paid 60",
        "What should I restock?",
        "What's today's profit?",
        "When does milk expire?",
        "What about the first one and charge ₹50?",
        "Show me sales",
        "₹40",
        "1",
        "മതി",
    ],
)
def test_unrelated_requests_and_new_writes_remain_outside_follow_up(shop, text):
    assert balances.follow_up(text, context(shop), shop, "en") is None


def test_live_request_context_can_change_voice_without_transmitting_financial_data(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "balances.db"))
    # This fixture exercises the local parser or its legacy provider contract.
    monkeypatch.setenv("TINKILI_INTERPRETER", "offline")
    monkeypatch.setenv("SARVAM_API_KEY", "test-only")
    monkeypatch.setattr(
        sarvam.httpx, "post", lambda *args, **kwargs: pytest.fail("No remote requests")
    )
    with TestClient(main.app) as client:
        original = client.get("/api/shop").json()

        def send(text, ctx=None):
            response = client.post(
                "/api/plan",
                json={
                    "text": text,
                    "revision": 0,
                    "lang": "en-IN",
                    "replyLang": "ml-IN",
                    "context": ctx,
                },
            )
            assert response.status_code == 200, response.text
            reply = response.json()
            assert reply["tab"] == "credit" and reply["privateSummary"]
            assert reply["speech"]["lang"] == "ml-IN"
            assert not any(
                s in reply["speech"]["text"] for s in ("Asha", "Ravi", "₹", "140", "450")
            )
            assert "token" not in reply
            return reply

        initial = send("Who owes me money?")
        assert initial["context"]["scope"] == "customer"
        person = send("What was their name?", initial["context"])
        assert person["lines"] == ["Asha"]
        assert "₹140" in send("How much?", person["context"])["lines"][0]
        sent = []

        def complete(url, **kwargs):
            sent.append(kwargs["json"])
            intent = dict(type="query", topic="credit", item="ALL", period="day", view="auto")
            content = {"choices": [{"message": {"content": json.dumps(intent)}}]}
            return httpx.Response(200, request=httpx.Request("POST", url), json=content)

        monkeypatch.setattr(sarvam.httpx, "post", complete)
        both = send("Who wants me the money?")
        assert len(sent) == 1 and not any(
            s in json.dumps(sent) for s in ("Asha", "Ravi", "140", "450")
        )
        assert "Customers who owe you" in both["lines"][0]
        assert any("Suppliers you owe" in line for line in both["lines"])
        assert client.get("/api/shop").json() == original


def test_followup_does_not_reverse_customer_and_supplier_debts(shop):
    for text, scope in [
        ("How much do they owe me?", "supplier"),
        ("How much do we owe them?", "customer"),
        ("How much did they request?", "customer"),
    ]:
        prompt = ask(shop, text, context(shop, scope))
        assert prompt["kind"] == "clarify" and "₹" not in str(prompt)
        assert "Asha" not in str(prompt) and "Ravi" not in str(prompt)


def test_unscoped_list_preserves_order_and_scopes_next_turn(shop):
    initial = ReportContext.model_validate(balances.report(shop, {}, "en")["context"])
    names = ask(shop, "What are their names?", initial)
    assert names["lines"] == ["1. Asha · Customers who owe you", "2. Ravi · Suppliers you owe"]
    second = ask(shop, "What about the second one?", names["context"])
    assert second["context"]["scope"] == "supplier" and "Ravi" in second["lines"][0]
    assert ask(shop, "How much?", second["context"])["lines"] == ["Ravi · ₹450"]


@pytest.mark.parametrize(
    ("question", "wrong", "right", "name"),
    [
        ("How much do they owe?", "supplier", "customer", "Asha"),
        ("How much does she owe?", "supplier", "customer", "Asha"),
        ("How much do they,  owe?", "supplier", "customer", "Asha"),
        ("What is the customer’s name?", "supplier", "customer", "Asha"),
        ("Who is that customer?", "supplier", "customer", "Asha"),
        ("What is that supplier's name?", "customer", "supplier", "Ravi"),
        ("When should I pay?", "customer", "supplier", "Ravi"),
        ("When do we need to pay?", "customer", "supplier", "Ravi"),
        ("When should they pay?", "supplier", "customer", "Asha"),
    ],
)
def test_subject_and_explicit_role_must_agree_with_scope(shop, question, wrong, right, name):
    rejected = ask(shop, question, context(shop, wrong))
    assert rejected["kind"] == "clarify"
    assert not any(x in str(rejected) for x in ("Ravi", "Asha", "₹", "2026-12"))
    current = ask(shop, question, context(shop, right))
    assert current["kind"] == "answer" and name in " ".join(current["lines"])


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("When is the due date?", "2026-12-28"),
        ("Can you tell me the name of that person?", "Asha"),
        ("What was, like, their name?", "Asha"),
    ],
)
def test_natural_short_references_use_active_customer(shop, question, expected):
    reply = ask(shop, question, context(shop))
    assert reply["kind"] == "answer" and expected in " ".join(reply["lines"])


def test_question_about_full_name_never_selects_a_shorter_match(shop):
    for q in (
        "Did Asha Kumar take credit?",
        "Has Asha Kumar taken credit?",
        "Did Asha and Raj buy on credit?",
    ):
        result = ask(shop, q)
        assert result["kind"] == "clarify" and "Asha" not in str(result)
    shop["accounts"]["another"] = dict(
        id="another",
        name="Asha Kumar",
        balance=3725,
        kind="customer",
        due=None,
        promise=None,
    )
    assert ask(shop, "Did Asha Kumar take credit?")["lines"] == ["Asha Kumar · ₹37.25"]


@pytest.mark.parametrize(
    ("question", "role", "amount"),
    [
        ("How much do our customers owe us?", "customer", "₹140"),
        ("How much do I owe my suppliers?", "supplier", "₹450"),
    ],
)
def test_collective_balance_questions_are_not_account_names(shop, question, role, amount):
    for ctx in (None, context(shop, "supplier"), context(shop, "customer")):
        answer = ask(shop, question, ctx)
        assert answer["kind"] == "answer" and answer["context"]["scope"] == role
        assert "account" not in answer["context"]
        assert amount in answer["lines"][0]


def test_only_a_reply_that_understood_nothing_keeps_the_conversation_subject(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "subject.db"))
    monkeypatch.setenv("TINKILI_INTERPRETER", "offline")
    monkeypatch.setenv("SARVAM_API_KEY", "test-only")

    def down(url, **kwargs):
        raise httpx.ConnectError("offline", request=httpx.Request("POST", url))

    monkeypatch.setattr(sarvam.httpx, "post", down)
    with TestClient(main.app) as client:

        def send(text, ctx=None):
            response = client.post(
                "/api/plan", json={"text": text, "revision": 0, "lang": "en-IN", "context": ctx}
            )
            assert response.status_code == 200, response.text
            return response.json()

        owed = send("Who owes me money?")["context"]
        unclear = send("Who wants me the money?", owed)
        assert unclear["kind"] == "clarify" and unclear["unresolved"] is True
        assert send("Customers", owed)["context"]["scope"] == "customer"
        moved = send("When did milk arrive?", owed)
        assert moved["kind"] == "clarify" and "unresolved" not in moved
