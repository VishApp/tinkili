import json
import logging
import mimetypes
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import (
    activity,
    analysis_reports,
    auth,
    balances,
    basket,
    invites,
    item_sales,
    language,
    learning,
    orders,
    photos,
    product_guide,
    questions,
    spoken,
    stock_language,
    store,
)
from .answers import answer
from .domain import IST, RuleError, requested_item, rs, start, view
from .locations import store_name
from .transactions import bill_question, combine, execute

DIST = Path(__file__).resolve().parents[1] / "web" / "dist"
User = Annotated[auth.Principal, Depends(auth.identify)]


def merchant(user: User):
    if user.role == "shopper":
        raise HTTPException(403, "Open the shopper view to continue.")
    return user


Merchant = Annotated[auth.Principal, Depends(merchant)]


def now():
    return datetime.now(IST)


def api_key():
    return os.environ.get("SARVAM_API_KEY", "").strip()


@asynccontextmanager
async def lifespan(app):
    auth.validate_config()
    if auth.config()["mode"] == "cloud":
        if not api_key():
            raise RuntimeError("A Sarvam secret is required in cloud mode.")
        if not (DIST / "index.html").is_file():
            raise RuntimeError("Build the counter app first.")
    app.state.db = store.make_store()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.state.clock = lambda: now()
app.middleware("http")(activity.monitor)
app.include_router(basket.router)
app.include_router(invites.router)
app.include_router(orders.router)
app.include_router(spoken.router)


def exact_json_amount(value):
    if not re.fullmatch(r"-?\d+\.\d+", value) or Decimal(value) != Decimal(str(float(value))):
        raise ValueError("Check decimal precision.")
    return float(value)


def unique_fields(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("Duplicate field.")
    return result


@app.middleware("http")
async def security(request: Request, call_next):
    path = request.url.path
    if path == "/studio.html" or path.startswith("/assets/studio-"):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    if request.method == "POST":
        uploads = {"/api/voice": 1_010_000, "/api/photos": photos.MAX_BYTES + 8192}
        ceiling = uploads.get(path, 32_768)
        length = request.headers.get("content-length", "")
        if (
            not length.isdecimal()
            or len(length) > 9
            or int(length) > ceiling
            or "transfer-encoding" in request.headers
        ):
            return JSONResponse(
                {"detail": "Request too large or missing its size."}, status_code=413
            )
        if path not in uploads:
            if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
                return JSONResponse({"detail": "Use a JSON request."}, status_code=415)
            try:
                body = await request.body()
                value = json.loads(
                    body,
                    parse_float=exact_json_amount,
                    object_pairs_hook=unique_fields,
                    parse_constant=lambda _: (_ for _ in ()).throw(ValueError()),
                )
                json.dumps(value, allow_nan=False, ensure_ascii=False).encode()
            except (ValueError, RecursionError, UnicodeError):
                return JSONResponse({"detail": "Check the submitted details."}, status_code=400)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "microphone=(self), camera=(self), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; "
        "form-action 'self'; img-src 'self' data: blob: https://www.gstatic.com https://*.razorpay.com; "
        "style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
        "script-src 'self' https://www.google.com https://www.gstatic.com https://www.recaptcha.net https://apis.google.com https://checkout.razorpay.com; "
        "frame-src 'self' https://*.firebaseapp.com https://www.google.com https://recaptcha.google.com https://www.recaptcha.net https://*.razorpay.com; "
        "connect-src 'self' https://*.googleapis.com https://*.firebaseapp.com https://www.google.com https://www.recaptcha.net https://*.razorpay.com https://*.razorpay.in"
    )
    if path.startswith("/api/") or path == "/healthz":
        response.headers["Cache-Control"] = "no-store"
    elif path in ("/", "/sw.js", "/index.html"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse(
        {"detail": "Check the command, quantities and selected shop."}, status_code=422
    )


class ReportContext(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    kind: Literal[
        "units",
        "sales",
        "stock",
        "restock",
        "inventory",
        "items_sold",
        "top",
        "slow",
        "unsold",
        "out",
        "bills",
        "profit",
        "average_bill",
        "margin",
        "units_total",
        "collected",
        "credit",
    ]
    view: Literal["auto", "compare", "trend", "breakdown"] | None = None
    metric: Literal["profit"] | None = None
    period: Literal["day", "week", "month"]
    item: str | None = Field(None, max_length=90)
    scope: Literal["customer", "supplier", "pending"] | None = None
    account: str | None = Field(None, pattern="^[0-9a-f]{32}$")
    revision: int | None = Field(None, ge=0)

    @model_validator(mode="after")
    def check_scope(self):
        if self.kind == "credit":
            if self.item or self.view or self.metric or self.revision is None:
                raise ValueError("Invalid balance context.")
            if self.account and self.scope not in ("customer", "supplier"):
                raise ValueError("Missing account scope.")
        elif self.scope or self.account or self.revision is not None:
            raise ValueError("Unexpected balance context.")
        return self


class Plan(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    revision: int = Field(ge=0)
    text: str | None = Field(None, max_length=2000)
    action: dict | None = None
    draft: dict | None = None
    lang: str = Field("en-IN", max_length=12)
    inputLang: str | None = Field(None, min_length=1, max_length=12)
    replyLang: str | None = Field(None, min_length=1, max_length=12)
    context: ReportContext | None = None
    reconsider: bool = False
    guide: product_guide.Guide | None = None


class PickupPreview(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    revision: int = Field(ge=0)
    item: str = Field(min_length=1, max_length=90)
    lang: str = Field(max_length=12)


class Confirm(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    token: str = Field(min_length=20, max_length=80, pattern="^[a-zA-Z0-9_-]+$")


def charging(user):
    return lambda n: app.state.db.charge(user.uid, user.ip, n)


def present(s, user, day):
    return dict(
        **view(s, day),
        demo=user.demo,
        role=user.role,
        shopId=user.shop_id,
        storeName=store_name(s) if user.demo else None,
        storeKey=user.store_key if user.demo else None,
        hasBuyers=bool(s.get("buyers") or s.get("invite", {}).get("until", 0) > time.time()),
        voice=bool(api_key()),
    )


def read(user, day):
    def get(s):
        if s is None:
            s = start(user.demo, day, user.store_key)
        if user.demo:
            orders.expire(s, now())
        return s, s

    return app.state.db.transact(user.shop_id, get)


def stale():
    raise HTTPException(409, "This review is out of date. Refresh and check the details again.")


def translate_plan(p, lang, user, reply_lang=None, render=None):
    activity.result(p["kind"])
    display = _translate_plan(p, lang, user)
    voice = display
    target = reply_lang or lang
    if language._code(target) != language._code(lang):
        if not api_key() or language._code(target).split("-")[0] not in language.DIRECT:
            return display
        voice = _translate_plan(render(target) if render else p, target, user)
    ticket = spoken.offer(voice, target, user, api_key()).get("speech")
    return {**display, "speech": ticket} if ticket else display


def _translate_plan(p, lang, user):
    if "original" in p or p.get("tab") == "credit":
        return p
    if not api_key() or lang.split("-")[0] == "en":
        return p
    original = "\n".join([p["title"], *p["lines"]])
    try:
        text = language.translate(original, "en", lang, api_key(), charging(user))
        parts = text.splitlines()
        if (
            len(parts) == 1 + len(p["lines"])
            and language.matches_script(text, lang)
            and all(
                x.strip() and language._numbers(x) == language._numbers(y)
                for x, y in zip(parts, original.splitlines())
            )
        ):
            return {**p, "title": parts[0], "lines": parts[1:], "original": original}
    except (ValueError, HTTPException):
        pass
    return p


@app.get("/api/health")
@app.get("/healthz")
def health():
    return {"ok": True}


@app.get("/api/config")
def settings():
    return auth.config()


@app.get("/api/shop")
def shop(user: Merchant):
    day = now().date().isoformat()
    return present(read(user, day), user, day)


@app.post("/api/photos")
def upload_photo(user: Merchant, photo: UploadFile = File(...)):
    app.state.db.check_active(user.shop_id)
    return photos.upload(app.state.db, user, photo)


@app.get("/api/photos/{photo_id}")
def product_photo(photo_id: str, user: User):
    return photos.fetch(app.state.db, user, photo_id)


@app.post("/api/voice")
def voice(user: User, audio: UploadFile = File(...), lang: str = Form("auto", max_length=12)):
    if user.role == "shopper":

        def check_link(s):
            invites.authorize(s, user)
            return s, None

        app.state.db.transact(user.shop_id, check_link)
    else:
        app.state.db.check_active(user.shop_id)
    if not api_key():
        raise HTTPException(503, "Voice isn’t configured. Type your command below.")
    try:
        text, detected = language.recognize(
            audio.file.read(1_000_000), lang, api_key(), charging(user)
        )
        activity.language(detected)
        return {"text": text, "lang": detected}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post("/api/pickup-preview")
def pickup_preview(b: PickupPreview, user: Merchant):
    day = now().date().isoformat()
    s = read(user, day)
    if s["revision"] != b.revision:
        stale()
    try:
        p = requested_item(s, b.item, day)
        invitation = (
            "Now in stock. Reply with the quantity you want and we’ll confirm before you come by."
        )
        if b.lang == "hinglish":
            invitation = "Ab available hai! Kitne chahiye? Reply karein, hum aapke aane se pehle confirm karenge."
        elif b.lang != "en":
            invitation = language.translate(invitation, "en", b.lang, api_key(), charging(user))
        unit = "" if p["unit"] == "piece" else f" / {p['unit']}"
        return {"text": f"{p['name']} · {rs(p['price'])}{unit}\n{invitation}"}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


class Remember(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    id: str = Field(pattern=r"^[a-f0-9]{32}$")


@app.post("/api/remember")
def remember(payload: Remember, user: Merchant):
    app.state.db.check_active(user.shop_id)
    if not learning.approve(app.state.db, user.shop_id, payload.id):
        raise HTTPException(409, "This suggestion has changed. Ask the question again.")
    return {"saved": True}


def report_for(shop, action, day, lang):
    topic = action.get("topic")
    if not isinstance(topic, str) or topic not in questions.TOPICS:
        raise RuleError("Choose a shop report.")
    if action.get("period", "day") not in ("day", "week", "month", "yesterday"):
        raise RuleError(questions.WINDOW)
    if action.get("view", "auto") not in ("auto", "compare", "trend", "breakdown"):
        raise RuleError("Choose a report view.")
    if action.get("item") and topic not in questions.PRODUCT:
        raise RuleError(questions.SCOPE)
    if derived := analysis_reports.render(shop, action, day):
        return derived
    if topic == "units":
        return item_sales.units_answer(shop, action, day)
    if topic == "advice":
        return item_sales.advice(view(shop, day), lang)
    return answer(shop, action, day, lang)


@app.post("/api/plan")
def plan(b: Plan, user: Merchant):
    if (b.text is None) == (b.action is None) or (
        b.action is not None and (b.draft is not None or b.guide is not None)
    ):
        raise HTTPException(422, "Send one command at a time.")
    day = now().date().isoformat()
    s = read(user, day)
    route = None
    guided = None
    changed = s["revision"] != b.revision
    if changed and (b.text is None or b.revision > s["revision"]):
        stale()
    try:
        language._code(b.lang)
        if b.replyLang:
            language._code(b.replyLang)
        activity.language(b.inputLang or b.lang)
        if b.context:
            activity.prior(b.context.kind)
        if b.text is not None:
            public = view(s, day)
            normalized = " ".join(language._digits(b.text).casefold().strip(" .?!।").split())
            normalized = normalized.replace("thirty days", "30 days").replace(
                "seven days", "7 days"
            )
            key = api_key()

            def credit_for(lang):
                return balances.follow_up(b.text, b.context, s, lang)

            if not b.reconsider:
                credit = credit_for(b.lang)
                if credit is not None:
                    activity.intent("credit")
                    activity.route("local")
                    return translate_plan(credit, b.lang, user, b.replyLang, credit_for)

            def guide_for(lang):
                return product_guide.turn(b.text, b.guide, public["products"], lang)

            guided = guide_for(b.lang)
            if guided and "kind" in guided:
                activity.intent("product")
                activity.route("local")
                return translate_plan(guided, b.lang, user, b.replyLang, guide_for)
            cached = None
            if (
                not guided
                and not questions.has_credit_words(normalized)
                and key
                and not b.reconsider
                and (questions.complex_request(normalized) or language._question(b.text))
            ):
                try:
                    cached = learning.lookup(app.state.db, user.shop_id, normalized, key)
                except Exception:
                    logging.warning("Question memory lookup unavailable")
                if cached:
                    route = "remembered"

            def resolve(model):
                nonlocal route
                route = "model"
                activity.route(route)
                return model()

            if (
                not guided
                and not cached
                and not b.reconsider
                and item_sales.wants_advice(normalized)
            ):
                activity.intent("advice")
                return translate_plan(
                    item_sales.advice(public, b.lang),
                    b.lang,
                    user,
                    b.replyLang,
                    lambda lang: item_sales.advice(public, lang),
                )
            follow = None
            if b.context and b.context.kind != "credit" and not guided and not b.reconsider:
                follow = item_sales.follow_up(normalized, b.context)
                if not follow:
                    follow = language.product_followup(normalized, b.context, public["products"])
            action = (
                guided
                or cached
                or follow
                or language.interpret(
                    b.text,
                    b.inputLang or b.lang,
                    public["products"],
                    public["accounts"],
                    key,
                    charging(user),
                    report_resolver=resolve if key else None,
                    force_report=b.reconsider,
                )
            )
            if changed and action.get("type") != "query":
                stale()
            adding = bool(re.match(r"^(?:(?:please|pls|kindly) )?add[ :]", b.text.strip(), re.I))
            if question := bill_question(s, action, b.draft, explicit_add=adding):
                return translate_plan(question, b.lang, user, b.replyLang)
        else:
            action = b.action
        a = combine(s, action, b.draft)
        activity.intent(a.get("topic") if a["type"] == "query" else a["type"])
        if a["type"] == "query":

            def report_in(lang):
                report = report_for(s, a, day, lang)
                return stock_language.localize(report, lang, s, a, day)

            result = report_in(b.lang)
            if b.text and api_key():
                result["route"] = route or "local"
                activity.route(result["route"])
                if route == "model" and not re.search(
                    r"\b(?:it|that|those|them|same|these)\b|^(?:and |what about |how about )",
                    normalized,
                ):
                    try:
                        rule = learning.suggest(
                            app.state.db, user.shop_id, normalized, key, a, b.inputLang or b.lang
                        )
                        if rule:
                            result["suggestion"] = rule
                    except Exception:
                        logging.warning("Could not save a question suggestion")
            return translate_plan(result, b.lang, user, b.replyLang, report_in)
        if a["type"] == "clarify":
            raise RuleError(
                a.get("message")
                if isinstance(a.get("message"), str)
                else "Please check your entry."
            )
        if a["type"] == "sale":
            a.setdefault("method", "cash")
        title, lines = execute(deepcopy(s), a, day, user.demo)
        if a["type"] == "product" and a.get("photo"):
            photos.validate(app.state.db, user.shop_id, a["photo"])
    except (RuleError, ValueError) as exc:
        return translate_plan(
            dict(kind="clarify", title="Check the details", lines=[str(exc)]),
            b.lang,
            user,
        )
    token = secrets.token_urlsafe(24)
    review = dict(kind="review", title=title, lines=lines, token=token, action=a)
    if guided:
        review["guided"] = True

        def review_in(lang):
            return product_guide.review(review, lang)

        review = translate_plan(review_in(b.lang), b.lang, user, b.replyLang, review_in)
    elif a["type"] == "payment":
        activity.result("review")
        review = balances.payment_review(review, s, language._code(b.lang).split("-")[0])
    else:
        review = translate_plan(review, b.lang, user, b.replyLang)

    def stage(state):
        if state is None or state["revision"] != b.revision:
            stale()
        state["pending"] = {
            user.uid: dict(
                token=token,
                action=a,
                day=day,
                revision=b.revision,
                expires=int(time.time()) + 600,
            )
        }
        return state, review

    return app.state.db.transact(user.shop_id, stage)


@app.post("/api/confirm")
def confirm(b: Confirm, user: Merchant):
    def apply(s):
        current = now()
        day = current.date().isoformat()
        if s is None:
            stale()
        if user.demo:
            orders.expire(s, current)
        if b.token in s["applied"]:
            return s, present(s, user, day)
        row = s["pending"].get(user.uid)
        if (
            not row
            or row["token"] != b.token
            or row["day"] != day
            or row["revision"] != s["revision"]
            or row["expires"] <= time.time()
        ):
            stale()
        try:
            activity.intent(row["action"]["type"])
            title, lines = execute(s, row["action"], day, user.demo)
        except RuleError:
            stale()
        s["history"].append(
            dict(
                time=current.isoformat(timespec="seconds"),
                title=title,
                lines=lines,
                undone=False,
            )
        )
        s["history"] = s["history"][-100:]
        s["pending"] = {}
        s["applied"] = (s["applied"] + [b.token])[-100:]
        s["revision"] += 1
        return s, present(s, user, day)

    return app.state.db.transact(user.shop_id, apply, related=photos.reconcile(user.shop_id))


if DIST.is_dir():
    # The slim runtime does not ship the system WebP media type.
    mimetypes.add_type("image/webp", ".webp")
    app.mount("/", StaticFiles(directory=DIST, html=True), name="counter")
