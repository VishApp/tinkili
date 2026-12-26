import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant import language, sarvam, spoken
from app.assistant.words import remove_label
from app.reports import balances
from app.shop import domain, transactions

QUESTION = "നമ്മുടെ ഷോപ്പിൽ നിന്ന് ആരെങ്കിലും ക്രെഡിറ്റ് അല്ലെങ്കിൽ കടങ്ങൾ വാങ്ങിച്ചായിരുന്നോ?"
DAY = "2026-12-26"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "conversation.db"))
    # This fixture exercises the local parser or its legacy provider contract.
    monkeypatch.setenv("TINKILI_INTERPRETER", "offline")
    monkeypatch.setenv("SARVAM_API_KEY", "voice-test")
    monkeypatch.setattr(sarvam.httpx, "post", lambda *a, **k: pytest.fail("Unexpected network"))
    with TestClient(main.app) as c:
        yield c


def ask(client, text, **changes):
    payload = dict(revision=0, text=text, lang="ml-IN", inputLang="ml-IN")
    reply = client.post("/api/plan", json={**payload, **changes})
    assert reply.status_code == 200, reply.text
    return reply.json()


@pytest.mark.parametrize(
    "text",
    [
        QUESTION,
        QUESTION.rstrip("?"),
        "ആരെങ്കിലും കടം വാങ്ങിയിട്ടുണ്ടോ?",
        "ആരൊക്കെ കടങ്ങൾ വാങ്ങിയിട്ടുണ്ട്?",
        "ആരെങ്കിലും പറ്റ് വാങ്ങിയിട്ടുണ്ടോ?",
        "ആരാണ് ബാക്കി തരാനുള്ളത്?",
        "എത്ര രൂപയാണ് ക്രെഡിറ്റിൽ ബാക്കിയുള്ളത്?",
        "Has anyone taken credit from the shop?",
        "Kya kisi ne udhaar kharida hai?",
        "क्या किसी ने उधार लिया है?",
        "Who still owes me?",
    ],
)
def test_debt_is_never_a_purchase_or_tea(client, text):
    p = ask(client, text, context=dict(kind="restock", item="tea", period="day"))
    assert p["tab"] == "credit" and p["privateSummary"]
    assert p["title"] == "പണം തരാനുള്ള ഉപഭോക്താക്കൾ"
    assert "Asha" in p["lines"][1] and "₹140" in p["lines"][0]
    assert "Ravi" not in str(p) and "Tea" not in str(p)
    assert p["speech"]["lang"] == "ml-IN"
    assert "ഒരു ഉപഭോക്താവിൽ" in p["speech"]["text"]
    assert not any(x in p["speech"]["text"] for x in ["Asha", "₹", "140", "Ravi"])
    assert "token" not in p and client.get("/api/shop").json()["revision"] == 0


def test_unicode_catalogue_words():
    assert remove_label(QUESTION, "ചായ")[1] == 0
    assert remove_label("ചായയ്ക്ക്", "ചായ")[1] == 0
    assert remove_label("ഒരു ചായ, ചായ", "ചായ")[1] == 2
    assert remove_label("tea leaves and tea", "tea")[1] == 2
    assert remove_label("ചായ\u200d", "ചായ")[1] == 0
    assert remove_label("दूधवाला", "दूध")[1] == 0
    public = domain.view(domain.start(True, DAY), DAY)
    cat = language.Catalog(public["products"], public["accounts"])
    assert language._query_item(QUESTION, cat) is None
    assert language._query_item("എത്ര ചായ വിറ്റു?", cat) == "tea"
    with pytest.raises(language._Unclear):
        language._report(dict(type="query", topic="restock", item="ചായ"), cat, QUESTION)


@pytest.mark.parametrize(
    "text",
    [
        "ഇന്ന് ക്രെഡിറ്റിൽ എത്ര വിൽപ്പന നടന്നു?",
        "ഇന്ന് കടമായി എത്ര രൂപയ്ക്ക് വിറ്റു?",
        "Did anyone buy on credit today?",
        "How much credit did we give today?",
    ],
)
def test_credit_during_period_is_not_an_outstanding_balance(client, text):
    p = ask(client, text)
    assert "കടമായി വിറ്റത്" in p["title"] and "₹0" in p["lines"][0]
    assert p["speech"]["lang"] == "ml-IN" and "Asha" not in str(p)


@pytest.mark.parametrize(
    "text",
    [
        "How much does Arun owe me?",
        "Did Asha request credit?",
        "How much do I owe Asha?",
        "How much does Ravi owe me?",
        "Who took credit today?",
    ],
)
def test_never_guess_an_account_or_historical_identity(client, text):
    p = ask(client, text, lang="en")
    assert p["kind"] == "clarify" and "token" not in p and "speech" not in p


def test_payments_remove_only_the_current_debt():
    s = domain.start(False, DAY)
    s["accounts"] = {
        "client": dict(name="Anu", id="client", balance=1875, kind="customer", due=None),
        "supplier": dict(name="Sona", id="supplier", balance=900, kind="supplier", due=None),
    }
    s["creditRequests"]["x"] = dict(name="New", amount=500)
    customer = dict(scope="customer")
    assert balances.report(s, customer, "en")["lines"] == ["Total ₹18.75", "Anu · ₹18.75"]
    assert "New" in balances.report(s, dict(scope="pending"), "en")["lines"][1]
    assert "Sona" in balances.report(s, dict(scope="supplier"), "en")["lines"][1]
    for amount in [10, 8.75]:
        transactions.execute(s, dict(type="payment", customer="Anu", amount=amount), DAY, False)
        report = balances.report(s, customer, "en")
        if amount == 10:
            assert report["lines"][0] == "Total ₹8.75"
    assert report["lines"] == ["No outstanding balance"] and "Anu" not in str(report)
    assert s["days"][DAY]["collected"] == 1875


@pytest.mark.parametrize("code", sorted(sarvam.DIRECT))
def test_aparna_for_every_spoken_locale(client, code, monkeypatch):
    p = ask(client, QUESTION, lang="en", replyLang=code)
    assert p["title"] == "Customers who owe you" and p["speech"]["lang"] == code + "-IN"
    assert "Asha" not in p["speech"]["text"]

    def post(path, key, charge, price, json):
        assert path == "text-to-speech" and json["speaker"] == "aparna_en_companion"
        assert json["language_code"] == p["speech"]["lang"]
        raise ValueError("No audio fixture")

    monkeypatch.setattr(sarvam, "post", post)
    with pytest.raises(ValueError, match="No audio fixture"):
        spoken._render(p["speech"]["text"], code + "-IN", "test", lambda n: None)


def test_unsupported_locale_never_sends_credit_details_or_reads_english(client):
    assert "speech" not in ask(client, QUESTION, lang="ur-IN")
    assert "speech" not in ask(client, QUESTION, lang="ml-IN", replyLang="as-IN")


@pytest.mark.parametrize("stop", ["മതി", "നിർത്തുക.", "end conversation", "बंद करो", "बस"])
def test_control_words_never_become_product_names(client, stop):
    p = ask(client, stop, guide={})
    assert p["cancelled"] and "guide" not in p and "token" not in p


def test_spoken_guide_and_advice_are_localized_without_translation(client):
    p = ask(client, "എന്റെ കടയിൽ ഒരു പുതിയ സാധനം വന്നു. അത് ചേർക്കാൻ സഹായിക്കുമോ?")
    assert p["guide"] == {} and p["speech"]["lang"] == "ml-IN"
    assert "പേര്" in p["speech"]["text"]
    p = ask(client, "നാരങ്ങ സോപ്പ്.", guide=p["guide"])
    assert "വില" in p["speech"]["text"] and not p["speech"]["text"].endswith("?.")
    p = ask(client, "വില ₹30, 12 പാക്കറ്റ്.", guide=p["guide"])
    assert p["kind"] == "review" and p["guided"] and p["action"]["qty"] == 12
    assert "₹30" in p["speech"]["text"] and "സേവ്" in p["speech"]["text"]
    assert "നാരങ്ങ" not in p["speech"]["text"]
    assert client.get("/api/shop").json()["revision"] == 0
    advice = ask(client, "വിൽപ്പന എങ്ങനെ കൂട്ടാം?")
    assert advice["speech"]["lang"] == "ml-IN" and "വിൽപ്പന" in advice["title"]
    assert client.get("/api/shop").json()["revision"] == 0


def test_reinterpreting_debt_does_not_drop_customer_scope():
    public = domain.view(domain.start(True, DAY), DAY)
    cat = language.Catalog(public["products"], public["accounts"])
    model = dict(type="query", topic="credit", item="ALL", view="auto", period="day")
    assert language._report(model.copy(), cat, QUESTION)["scope"] == "customer"
    with pytest.raises(language._Unclear):
        language._report({**model, "topic": "restock"}, cat, QUESTION)
    with pytest.raises(language._Unclear):
        language._report(model.copy(), cat, "How much does Arun owe me?")
