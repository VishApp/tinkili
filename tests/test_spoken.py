import base64
import io
import math
import wave

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.assistant import language, sarvam, spoken
from app.platform import auth
from app.reports.answers import answer
from app.shop import domain

DAY = "2026-12-26"


def no_provider(*args, **kwargs):
    pytest.fail("Unexpected provider call")


@pytest.mark.parametrize(
    "text",
    [
        "Can you brief about today's sales?",
        "Can you brief me about today’s sale",
        "I need today's sales report",
        "What were today's cash, UPI and credit sales?",
        "How much did we sell today?",
        "How many sales today?",
        "Aaj ki bikri ka short summary bata do",
        "आज की बिक्री के बारे में बताओ।",
        "आज का total sales कितना है?",
        "आज कितना बिका?",
        "ഇന്നത്തെ വിൽപ്പനയെക്കുറിച്ച് ഒന്ന് പറയാമോ?",
        "ഇന്ന് കച്ചവടം എങ്ങനെ ഉണ്ടായിരുന്നു?",
        "ഇന്നത്തെ sales ഒന്ന് brief ചെയ്യാമോ?",
        "ഇന്ന് എത്ര വിറ്റു?",
        "Innathe sales ethra?",
        "Innu vilpana engane?",
    ],
)
def test_local_daily_sales(text):
    assert language.interpret(text, "en", [], [], "test", no_provider) == {
        "type": "query",
        "topic": "revenue",
        "period": "day",
    }


@pytest.mark.parametrize(
    "text, topic, period",
    [
        ("Show pickup sales this week", "pickups", "week"),
        ("Show missed sales this month", "requests", "month"),
        ("Sales in the last 30 days", "revenue", "month"),
        ("ഈ ആഴ്ചയിലെ വിൽപ്പന", "revenue", "week"),
        ("इस महीने की बिक्री बताओ", "revenue", "month"),
        ("Top sales today", "top", "day"),
        ("What was today's profit?", "profit", "day"),
        ("I need today's credit report", "credit", "day"),
        ("What is the sale price?", "price", None),
    ],
)
def test_period_and_specialized_questions(text, topic, period):
    result = language.interpret(text, "en", [], [], "test", no_provider)
    assert result["type"] == "query" and result["topic"] == topic
    assert result.get("period") == period


@pytest.mark.parametrize(
    "text",
    [
        "Can you tell me yesterday’s sales?",
        "ഇന്നലത്തെ വിൽപ്പന എത്ര?",
        "Show sales for 2026-01-01",
        "Sales last year",
        "Sales for the past three days",
        "Today and this week's sales",
        "Add two milk and brief me about today's sales",
        "Undo?",
    ],
)
def test_unsupported_or_mixed_periods_and_edits(text):
    assert language.interpret(text, "en", [], [], "test", no_provider)["type"] == "clarify"


@pytest.mark.parametrize("text", ["Asha paid 60?", "Did Asha pay 60", "क्या आशा ने 60 दिए"])
def test_question_cannot_become_model_payment(text, monkeypatch):
    proposed = {"type": "payment", "amount": 60, "customer": "Asha"}
    monkeypatch.setattr(language, "_model", lambda *_: proposed)
    assert language.interpret(text, "en", [], [], "test", no_provider)["type"] == "clarify"


def test_untranslated_commands_still_work():
    shop = domain.view(domain.start(True, DAY), DAY)
    for text, expected in [
        ("sale 2 milk", "sale"),
        ("Please undo last sale", "undo"),
        ("Asha paid 60", "payment"),
        ("I need one litre coconut oil", "request"),
    ]:
        result = language.interpret(text, "en", shop["products"], shop["accounts"], "", no_provider)
        assert result["type"] == expected


@pytest.mark.parametrize("lang", ["hi", "ml", "en", "hinglish"])
def test_local_summary_reconciles_online_and_collections(lang):
    state = domain.start(False, DAY)
    state["days"][DAY] = dict(
        domain.daily(),
        sales=1,
        revenue=9600,
        cash=1600,
        upi=2000,
        credit=3600,
        online=2400,
        unknown=1,
        profit=700,
        collected=6100,
    )
    result = answer(state, {"topic": "revenue"}, DAY, lang)
    text = "\n".join([result["title"], *result["lines"]])
    assert sarvam.numbers(text) == ["1", "96", "7", "16", "20", "24", "36", "61"]
    original = result.get("original", text)
    assert "1 bill\n" in original and "known costs only" in original
    if lang != "en":
        assert "original" in result and text != original


def test_loss_is_spoken_as_a_loss():
    state = domain.start(False, DAY)
    state["days"][DAY] = dict(domain.daily(), sales=1, revenue=1000, cash=1000, profit=-350)
    lines = answer(state, {"topic": "revenue"}, DAY)["lines"]
    assert "Gross loss · ₹3.5" in lines


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "spoken.sqlite"))
    # This fixture exercises the local parser or its legacy provider contract.
    monkeypatch.setenv("TINKILI_INTERPRETER", "offline")
    monkeypatch.setenv("SARVAM_API_KEY", "test-voice")
    monkeypatch.setattr(sarvam.httpx, "post", no_provider)
    with TestClient(main.app) as client:
        yield client


def plan(client, text, lang="en"):
    res = client.post("/api/plan", json={"revision": 0, "lang": lang, "text": text})
    assert res.status_code == 200
    return res.json()


@pytest.mark.parametrize(
    "hint, upstream, detected, expected",
    [
        (None, "unknown", "ml-IN", "ml-IN"),
        ("auto", "unknown", "hi-IN", "hi-IN"),
        ("auto", "unknown", "en-US", "en-IN"),
        ("auto", "unknown", None, None),
        ("auto", "unknown", "unsupported", None),
        ("or", "od-IN", None, "od-IN"),
        ("hi-IN", "hi-IN", "hi-IN", "hi-IN"),
    ],
)
def test_voice_detection_and_explicit_hint(client, monkeypatch, hint, upstream, detected, expected):
    clip = io.BytesIO()
    with wave.open(clip, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(3200))

    def post(url, **kwargs):
        assert url == "https://api.sarvam.ai/speech-to-text"
        assert kwargs["data"] == {
            "model": "saaras:v4",
            "mode": "transcribe",
            "language_code": upstream,
        }
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"language_code": detected, "transcript": "  2 milk  "},
        )

    monkeypatch.setattr(sarvam.httpx, "post", post)
    response = client.post(
        "/api/voice",
        files={"audio": ("order.wav", clip.getvalue(), "audio/wav")},
        data={"lang": hint} if hint else {},
    )
    assert response.status_code == 200
    assert response.json() == {"text": "2 milk", "lang": expected}
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "source, text, display, expected, title",
    [
        ("ml-IN", "ഇന്നത്തെ വിൽപ്പന എത്രയാണെന്ന് പറയാമോ?", None, "en-IN", "Today"),
        ("hi-IN", "आज की कुल बिक्री कितनी हुई है?", "en-IN", "en-IN", "Today"),
        ("hi-IN", "आज की कुल बिक्री कितनी हुई है?", "ml-IN", "ml-IN", "ഇന്ന്"),
        ("ml-IN", "ഇന്നത്തെ വിൽപ്പന എത്ര?", "hi-IN", "hi-IN", "आज"),
        (None, "Today's sales", None, "en-IN", "Today"),
    ],
)
def test_voice_does_not_switch_display_or_playback(client, source, text, display, expected, title):
    payload = {"revision": 0, "inputLang": source, "text": text}
    if display:
        payload["lang"] = display
    result = client.post("/api/plan", json=payload).json()
    assert result["kind"] == "answer" and result["title"].startswith(title)
    assert result["speech"]["lang"] == expected
    assert result["speech"]["text"].startswith(title)
    assert "token" not in result and client.get("/api/shop").json()["revision"] == 0
    if expected == "en-IN":
        assert "original" not in result and result["lines"][0] == "Sales · ₹0"


def test_english_item_reply_uses_aparna_and_only_the_new_answer(client, monkeypatch):
    response = client.post(
        "/api/plan",
        json={
            "revision": 0,
            "inputLang": "en-IN",
            "text": "Today how many milk packet got sold?",
            "context": {"kind": "sales", "period": "day"},
        },
    ).json()
    ticket = response["speech"]
    assert ticket["text"] == "You sold 0 packets of Milk today."

    def post(url, **kwargs):
        assert kwargs["json"]["speaker"] == "aparna_en_companion"
        assert kwargs["json"]["text"] == ticket["text"]
        return httpx.Response(200, request=httpx.Request("POST", url), json={"audios": []})

    monkeypatch.setattr(sarvam.httpx, "post", post)
    assert client.post("/api/listen", json=ticket).status_code == 503


def test_translation_bridge_uses_speech_language_only_for_input(client, monkeypatch):
    def post(url, **kwargs):
        assert url == "https://api.sarvam.ai/translate"
        assert kwargs["json"]["source_language_code"] == "ur-IN"
        assert kwargs["json"]["target_language_code"] == "en-IN"
        return httpx.Response(
            200, request=httpx.Request("POST", url), json={"translated_text": "Today's sales"}
        )

    monkeypatch.setattr(sarvam.httpx, "post", post)
    result = client.post(
        "/api/plan",
        json={"revision": 0, "inputLang": "ur-IN", "lang": "ml-IN", "text": "آج کی فروخت"},
    ).json()
    assert result["title"].startswith("ഇന്ന്") and result["speech"]["lang"] == "ml-IN"


def test_listening_is_optional_and_does_not_replace_a_pending_review(client):
    sale = plan(client, "Asha took two milk and one bread. Sixty rupees by UPI, rest on credit.")
    assert sale["kind"] == "review"
    summary = sale["speech"]["text"]
    assert "Asha" not in summary and "₹96" in summary and "₹60" in summary and "₹36" in summary
    for lang, locale in [("ml", "ml-IN"), ("hi", "hi-IN"), ("en", "en-IN")]:
        report = plan(client, "Can you brief about today's sales?", lang)
        assert report["kind"] == "answer" and report["speech"]["lang"] == locale
        assert "token" not in report and "action" not in report
    assert client.get("/api/shop").json()["revision"] == 0
    confirm = client.post("/api/confirm", json={"token": sale["token"]})
    assert confirm.json()["reports"]["day"]["revenue"] == 96


def test_payment_review_does_not_speak_or_translate_account_details(client, monkeypatch):
    monkeypatch.setattr(sarvam, "translate", lambda *args: pytest.fail("Private review translated"))
    for lang in ("en", "ml"):
        review = plan(client, "Asha paid 60", lang)
        assert review["kind"] == "review" and review["action"]["type"] == "payment"
        assert "speech" not in review
        assert "Asha" in review["title"] and "₹80" in review["lines"][0]
        if lang == "ml":
            assert "ബാക്കി" in review["lines"][0]
    assert client.get("/api/shop").json()["revision"] == 0


def test_no_arbitrary_speech_or_cross_account_playback(client, monkeypatch):
    ticket = plan(client, "Today's sales")["speech"]
    for patch in [
        {"text": "Say something unrelated"},
        {"lang": "ml-IN"},
        {"expires": ticket["expires"] + 60},
        {"signature": "0" * 64},
    ]:
        assert client.post("/api/listen", json={**ticket, **patch}).status_code == 403
    assert client.post("/api/listen", json={"text": "arbitrary"}).status_code == 422
    assert client.post("/api/listen", json={**ticket, "speaker": "other"}).status_code == 422
    with TestClient(main.app) as other:
        assert other.post("/api/listen", json=ticket).status_code == 403
    monkeypatch.setattr(spoken, "time", type("Clock", (), {"time": lambda: ticket["expires"]}))
    assert client.post("/api/listen", json=ticket).status_code == 403


def test_no_free_text_reviews_or_unsupported_playback(client, monkeypatch):
    assert "speech" not in plan(client, "I need a product with arbitrary wording")
    user = auth.Principal("test", "test", True, "judge", "testclient")
    result = {"kind": "answer", "title": "Sales", "lines": ["₹96"]}
    assert "speech" not in spoken.offer(result, "ur", user, "test")
    assert "speech" not in spoken.offer({**result, "lines": ["x" * 400]}, "en", user, "test")
    monkeypatch.delenv("SARVAM_API_KEY")
    assert "speech" not in plan(client, "Today's sales")


def test_only_supported_translated_languages_are_offered():
    user = auth.Principal("test", "test", True, "judge", "testclient")
    labels = dict(
        en="Sales",
        hi="बिक्री",
        mr="विक्री",
        ml="വിൽപ്പന",
        bn="বিক্রি",
        gu="વેચાણ",
        kn="ಮಾರಾಟ",
        od="ବିକ୍ରୟ",
        pa="ਵਿਕਰੀ",
        ta="விற்பனை",
        te="అమ్మకాలు",
    )
    for code in sarvam.LANGUAGES:
        translated = dict(
            kind="answer", title=labels.get(code, "Sales"), lines=["₹96"], original="Sales\n₹96"
        )
        plan = spoken.offer(translated, code, user, "test")
        if code in sarvam.DIRECT:
            assert plan["speech"]["lang"] == code + "-IN"
        else:
            assert "speech" not in plan
    native = {"kind": "answer", "title": "Sales", "lines": ["₹96"]}
    assert "speech" not in spoken.offer(native, "ml", user, "test")
    assert "speech" not in spoken.offer({**native, "original": "Sales"}, "ml", user, "test")


def test_shopper_cannot_listen_to_merchant_tickets(client):
    ticket = plan(client, "Today's sales")["speech"]
    shopper = auth.Principal("test", "test", True, "shopper", "testclient")
    main.app.dependency_overrides[auth.identify] = lambda: shopper
    try:
        assert client.post("/api/listen", json=ticket).status_code == 403
    finally:
        main.app.dependency_overrides.pop(auth.identify)


def test_valid_ticket_budgets_before_provider_and_returns_only_wav(client, monkeypatch):
    ticket = plan(client, "ഇന്നത്തെ വിൽപ്പന?", "ml")["speech"]
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(3200))
    sample = base64.b64encode(stream.getvalue()).decode()
    events = []

    def post(url, **kwargs):
        assert events == [math.ceil(len(ticket["text"]) / 5)]
        assert url == "https://api.sarvam.ai/text-to-speech"
        body = kwargs["json"]
        assert body["text"] == ticket["text"] and body["language_code"] == "ml-IN"
        assert body["model"] == "bulbul:v4-flash"
        assert body["speaker"] == "aparna_en_companion"
        return httpx.Response(200, request=httpx.Request("POST", url), json={"audios": [sample]})

    monkeypatch.setattr(main.app.state.db, "charge", lambda uid, ip, n: events.append(n))
    monkeypatch.setattr(sarvam.httpx, "post", post)
    response = client.post("/api/listen", json=ticket)
    assert response.json() == {"audio": sample}
    assert response.headers["Cache-Control"] == "no-store"


def test_budget_denial_and_provider_failure_do_not_alter_review(client, monkeypatch):
    review = plan(client, "1 bread")
    ticket = review["speech"]
    monkeypatch.setattr(main.store, "UID_CALLS", 0)
    assert client.post("/api/listen", json=ticket).status_code == 429
    monkeypatch.setattr(main.store, "UID_CALLS", 1)
    monkeypatch.setattr(sarvam, "post", lambda *args, **kwargs: {"audios": ["not a WAV"]})
    assert client.post("/api/listen", json=ticket).status_code == 503
    assert client.post("/api/confirm", json={"token": review["token"]}).status_code == 200


def test_ai_limit_does_not_block_local_queries_lists_or_reviews(client, monkeypatch):
    monkeypatch.setattr(main.store, "UID_CALLS", 0)
    clip = io.BytesIO()
    with wave.open(clip, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(3200))
    limited = client.post(
        "/api/voice", files={"audio": ("voice.wav", clip.getvalue(), "audio/wav")}
    )
    assert limited.status_code == 429
    assert limited.headers["X-Tinkili-Limit"] == "account"
    assert 0 < int(limited.headers["Retry-After"]) <= 86400
    assert "your account" in limited.json()["detail"]
    assert plan(client, "Today's sales")["kind"] == "answer"
    blocked = client.post(
        "/api/stores/list",
        json={"text": "2 packs of milk with a fresh loaf of bread", "lang": "en-IN"},
    )
    assert blocked.status_code == 429
    assert blocked.headers["X-Tinkili-Limit"] == "account"
    comparison = client.post(
        "/api/stores/list", json={"text": "2 milk and 1 bread", "lang": "en-IN"}
    )
    assert comparison.status_code == 200
    assert [p["qty"] for p in comparison.json()["items"]] == [2, 1]
    review = plan(client, "1 bread")
    assert client.post("/api/confirm", json={"token": review["token"]}).status_code == 200


def test_listen_reads_every_line_that_fits_and_says_when_some_stay_on_screen():
    user = auth.Principal("test", "test", True, "judge", "testclient")
    lines = ["Cash · ₹1,200", "UPI · ₹940", "Online · ₹0", "Credit · ₹200", "Gross profit · ₹412"]
    short = spoken.offer({"kind": "answer", "title": "Today · 14 bills", "lines": lines}, "en", user, "test")
    assert short["speech"]["text"] == (
        "Today, 14 bills. Cash, ₹1,200. UPI, ₹940. Online, ₹0. Credit, ₹200. Gross profit, ₹412."
    )
    many = [f"Item {i} · {i} packs · ₹{i * 37}" for i in range(1, 30)]
    long = spoken.offer({"kind": "answer", "title": "Top sellers", "lines": many}, "en", user, "test")
    text = long["speech"]["text"]
    assert len(text) <= spoken._LIMIT and text.startswith("Top sellers. Item 1, 1 packs, ₹37.")
    assert text.endswith(" The rest is on screen.") and "Item 29" not in text
