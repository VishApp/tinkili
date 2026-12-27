import json
import mimetypes
import os
import re
import secrets
import time
import traceback
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from app.assistant import (
    aliases,
    language,
    learning,
    patterns,
    product_guide,
    receipt_text,
    receiving,
    retrieval,
    routing,
    sarvam,
    semantics,
    spoken,
    turn,
)
from app.assistant.reports import report_for
from app.assistant.schemas import Plan
from app.orders import api as order_api
from app.orders import basket
from app.orders import lifecycle as orders
from app.platform import activity, auth, checks, invites, store
from app.reports import balances, stock_language
from app.shop import photos
from app.shop.demo_catalogue import hydrate_demo_labels
from app.shop.domain import IST, RuleError, requested_item, rs, start, view
from app.shop.locations import store_name
from app.shop.transactions import bill_question, combine, execute

DIST = Path(__file__).resolve().parents[1] / "web" / "dist"
UNSTATED_METHOD = "Payment method not stated · recorded as cash. Say UPI to change it."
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
        if semantics.enabled(api_key()):
            from app.assistant import encoder

            if all((encoder.ROOT / Path(name).name).is_file() for name in encoder.FILES):
                encoder.embed("")
    app.state.db = store.make_store()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.state.clock = lambda: now()
app.middleware("http")(activity.monitor)
app.include_router(basket.router)
app.include_router(invites.router)
app.include_router(order_api.router)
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
            hydrate_demo_labels(s)
        orders.expire(s, now())
        return s, s

    return app.state.db.transact(user.shop_id, get)


def stale():
    raise HTTPException(409, "This review is out of date. Refresh and check the details again.")


def translate_plan(p, lang, user, reply_lang=None, render=None):
    activity.result(p["kind"])
    display = _translate_plan(p, lang, user)
    if display.get("kind") == "guide" and display.get("lines"):
        field = display.get("field")
        numeric = field in ("qty", "price")
        value = {"type": "number" if numeric else "text", "label": display["lines"][0]}
        if numeric:
            value.update(min=0 if field == "qty" else 0.01, step=1 if field == "qty" else 0.01)
        spec = display.get("form") or {"facts": [], "fields": [value]}
        display = {**display, "form": {**spec, "fields": [
            {**entry, "label": display["lines"][0]} for entry in spec["fields"]
        ]}}
    voice = display
    target = reply_lang or lang
    if sarvam.language_code(target) != sarvam.language_code(lang):
        if not api_key() or sarvam.language_code(target).split("-")[0] not in sarvam.DIRECT:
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
        text = sarvam.translate(original, "en", lang, api_key(), charging(user))
        parts = text.splitlines()
        if (
            len(parts) == 1 + len(p["lines"])
            and sarvam.matches_script(text, lang)
            and all(
                x.strip() and sarvam.numbers(x) == sarvam.numbers(y)
                for x, y in zip(parts, original.splitlines())
            )
        ):
            return {**p, "title": parts[0], "lines": parts[1:], "original": original}
    except (ValueError, HTTPException):
        pass
    return {**p, "translationFallback": True}


@app.get("/api/health")
@app.get("/healthz")
def health():
    return {"ok": True}


@app.get("/api/config")
def settings():
    return {**auth.config(), "spokenLanguages": sorted(sarvam.DIRECT)}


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
        text, detected = sarvam.recognize(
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
            invitation = sarvam.translate(invitation, "en", b.lang, api_key(), charging(user))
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


@app.get("/api/remember")
def saved_reports(user: Merchant):
    app.state.db.check_active(user.shop_id)
    return learning.merchant_rules(app.state.db, user.shop_id)


@app.post("/api/forget")
def forget_report(payload: Remember, user: Merchant):
    app.state.db.check_active(user.shop_id)
    return learning.forget(app.state.db, user.shop_id, payload.id)


class LearnedName(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    phrase: str = Field(min_length=1, max_length=80)


@app.get("/api/learned-names")
def learned_names(user: Merchant):
    app.state.db.check_active(user.shop_id)
    return app.state.db.transact(user.shop_id, lambda s: (s, aliases.listing(s or {})))


@app.post("/api/learned-names/forget")
def forget_learned_name(payload: LearnedName, user: Merchant):
    app.state.db.check_active(user.shop_id)

    def drop(s):
        if s is None:
            stale()
        try:
            aliases.revoke(s, payload.phrase)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from None
        # Reviews prepared with the old meaning must be prepared again.
        s["pending"] = {}
        s["revision"] += 1
        return s, {"forgotten": True, "revision": s["revision"], "names": aliases.listing(s)}

    return app.state.db.transact(user.shop_id, drop)


def _named(picks, action):
    """Picks whose product the action still contains; only those may be learned."""
    used = json.dumps(action, ensure_ascii=False)
    return [pick for pick in picks or () if json.dumps(pick["item"]) in used] or None


def current_receipt(s, user, b, day):
    if not b.receipt:
        return None
    row = s["pending"].get(user.uid)
    if (
        not row or row.get("receipt") != b.receipt or row["day"] != day
        or row["revision"] != s["revision"] or row["expires"] <= time.time()
    ):
        stale()
    return {**row["action"], "full": True} if row.get("full") else row["action"]


def issue_plan(
    user, b, day, action, response, *, full=False, candidate=None, sample=None, alias=None
):
    receipt = secrets.token_urlsafe(24) if action and action["type"] == "receive" else None

    def stage(state):
        if state is None or state["revision"] != b.revision:
            stale()
        current_receipt(state, user, b, day)
        if action is None:
            state["pending"].pop(user.uid, None)
            return state, response
        row = dict(token=response.get("token"), action=action, day=day,
                   revision=b.revision, expires=int(time.time()) + 600)
        if sample:
            row["learning"] = sample
        if candidate:
            row["phrase"] = candidate
        if alias:
            row["alias"] = alias
        if receipt:
            row["receipt"] = receipt
            row["full"] = full
        state["pending"] = {
            uid: pending for uid, pending in state["pending"].items()
            if pending["expires"] > time.time() and pending["revision"] == b.revision
        }
        state["pending"][user.uid] = row
        return state, {**response, "receipt": receipt} if receipt else response

    return app.state.db.transact(user.shop_id, stage)


@app.post("/api/plan")
def plan(b: Plan, user: Merchant):
    if (b.text is None) == (b.action is None) or (
        b.action is not None and (b.draft is not None or b.guide is not None or b.receipt)
    ) or (b.receipt and (b.guide is not None or b.reconsider)) or (
        b.pick and (b.text is None or b.receipt or b.guide is not None)
    ):
        raise HTTPException(422, "Send one command at a time.")
    day = now().date().isoformat()
    s = read(user, day)
    route = None
    guided = None
    picked = None
    full = False
    changed = s["revision"] != b.revision
    if changed and (b.text is None or b.revision > s["revision"]):
        stale()
    try:
        sarvam.language_code(b.lang)
        if b.replyLang:
            sarvam.language_code(b.replyLang)
        activity.language(b.inputLang or b.lang)
        if b.context:
            activity.prior(b.context.kind)
        key = api_key()
        if b.text is not None:
            public = view(s, day)
            normalized = routing.normalize(b.text)
            previous = current_receipt(s, user, b, day)
            if previous is not None:
                picked = list(s["pending"][user.uid].get("alias") or ())
            products = aliases.extend(public["products"], s)
            if b.pick:
                picked = aliases.redeem(user, b.text, b.pick.ticket, b.pick.item, key)
                chosen = {}
                for pick in picked:
                    chosen.setdefault(pick["item"], []).append(pick["phrase"])
                products = [
                    {**p, "aliases": [*p.get("aliases", ()), *chosen[p["id"]]]}
                    if p["id"] in chosen
                    else p
                    for p in products
                ]
            interpreter = routing.CounterInterpreter(b, products, s, user, key, charging(user))
            if semantics.enabled(key):
                command = turn.interpret(interpreter, s, day, previous, app.state.db)
                if command.get("type") == "query":
                    from app.reports.grounding import ground
                    command = ground(command, b.text, s, b.context)
                if command.get("kind") == "navigate":
                    return dict(kind="answer", destination="orders", title="Orders", lines=[])
                if command.get("kind"):
                    return translate_plan(command, b.lang, user, b.replyLang)
                if command["type"] == "product" and not command.get("item"):
                    guided = command
            else:
                command = None if b.reconsider else routing.command(
                    b, public, day, previous, interpreter.resolve
                )
            activity.route(interpreter.route or "local")
            if command and command["type"] == "discard_receipt":
                activity.intent("receive")
                response = dict(kind="answer", cancelled=True, title="Delivery cancelled",
                                lines=["Stock and payments haven’t changed."])
                return issue_plan(user, b, day, None, translate_plan(response, b.lang, user, b.replyLang))

            def credit_for(lang):
                return balances.follow_up(b.text, b.context, s, lang)

            if not b.reconsider and not command:
                credit = credit_for(b.lang)
                if credit is not None:
                    activity.intent("credit")
                    activity.route("local")
                    return translate_plan(credit, b.lang, user, b.replyLang, credit_for)

            def guide_for(lang):
                return product_guide.turn(b.text, b.guide, public["products"], lang)

            order = None if b.reconsider or command else language.order_query(
                normalized, public["products"], public["accounts"], b.context
            )
            guided = guided if command else None if order else guide_for(b.lang)
            if guided and "kind" in guided:
                activity.intent("product")
                activity.route("local")
                return translate_plan(guided, b.lang, user, b.replyLang, guide_for)
            if command or order or guided:
                action, route = command or order or guided, interpreter.route or "local"
            else:
                action, route = routing.select(
                    b, normalized, public, app.state.db, user.shop_id, interpreter
                )
            if changed and action.get("type") != "query":
                stale()
            if action.get("type") == "receive":
                activity.intent("receive")
                full = action.get("full", False)
                if prompt := receiving.prepare(action, public["products"]):
                    def delivery_in(lang):
                        return receipt_text.guide(prompt, action, s["products"][action["item"]], lang)

                    guide = translate_plan(delivery_in(b.lang), b.lang, user, b.replyLang, delivery_in)
                    return issue_plan(
                        user, b, day, action, guide, full=full, alias=_named(picked, action)
                    )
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
            if b.text and key:
                routing.record_report(
                    result, route, b, normalized, a, app.state.db, user.shop_id, key
                )
            return translate_plan(result, b.lang, user, b.replyLang, report_in)
        if a["type"] == "clarify":
            raise RuleError(
                a.get("message")
                if isinstance(a.get("message"), str)
                else "Please check your entry."
            )
        unstated = (
            a["type"] in ("sale", "payment") and "method" not in a and a.get("paid") != 0
        )
        if a["type"] in ("sale", "payment"):
            a.setdefault("method", "cash")
        title, lines = execute(deepcopy(s), a, day, user.demo)
        if a["type"] == "product" and a.get("photo"):
            photos.validate(app.state.db, user.shop_id, a["photo"])
    except aliases.ProductChoice as exc:
        options = [
            dict(id=sku, name=s["products"][sku]["name"], unit=s["products"][sku]["unit"])
            for sku in exc.options
            if sku in s["products"]
        ]
        choice = dict(
            kind="choose",
            title="Which product?",
            lines=[str(exc)],
            options=options,
            ticket=aliases.offer(
                user, b.text, exc.phrase, [o["id"] for o in options], key, earlier=picked or ()
            ),
            phrase=exc.phrase,
        )
        return translate_plan(choice, b.lang, user)
    except (RuleError, ValueError, language._Unclear) as exc:
        frames = [f for f, _ in traceback.walk_tb(exc.__traceback__)
                  if f.f_globals["__name__"].startswith("app.")]
        if frames and frames[-1].f_code is not plan.__code__:
            checks.record(checks.site(frames[-1]))
        question = dict(kind="clarify", title="Check the details", lines=[str(exc)])
        if isinstance(exc, sarvam.Unresolved):
            question["unresolved"] = True
        return translate_plan(question, b.lang, user)
    token = secrets.token_urlsafe(24)
    if unstated:
        lines = [*lines, UNSTATED_METHOD]
    review = dict(kind="review", title=title, lines=lines, token=token, action=a)
    if guided:
        review["guided"] = True

        def review_in(lang):
            return product_guide.review(review, lang)

        review = translate_plan(review_in(b.lang), b.lang, user, b.replyLang, review_in)
    elif a["type"] == "payment":
        activity.result("review")
        review = balances.payment_review(review, s, sarvam.language_code(b.lang).split("-")[0])
        if unstated and UNSTATED_METHOD not in review["lines"]:
            review["lines"] = [*review["lines"], UNSTATED_METHOD]
    elif a["type"] == "receive":
        def receipt_in(lang):
            return receipt_text.review(review, lang)

        review = translate_plan(receipt_in(b.lang), b.lang, user, b.replyLang, receipt_in)
    else:
        review = translate_plan(review, b.lang, user, b.replyLang)

    candidate = None
    if b.text and interpreter.route:
        review["route"] = interpreter.route
        activity.route(interpreter.route)
        candidate = interpreter.candidate
    sample = getattr(interpreter, "sample", None) if b.text else None
    alias = _named(picked, a) if b.text and a["type"] != "query" else None
    return issue_plan(
        user, b, day, a, review, full=full, candidate=candidate, sample=sample, alias=alias
    )


@app.post("/api/discard")
def discard(b: Confirm, user: Merchant):
    def remove(s):
        if s is None:
            stale()
        row = s["pending"].get(user.uid)
        if row and b.token in (row.get("receipt"), row.get("token")):
            s["pending"].pop(user.uid)
        return s, {"discarded": True}

    return app.state.db.transact(user.shop_id, remove)


@app.post("/api/confirm")
def confirm(b: Confirm, user: Merchant):
    def apply(s):
        current = now()
        day = current.date().isoformat()
        if s is None:
            stale()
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
        if isinstance(s["undo"], dict):
            if sample := row.get("learning"):
                retrieval.train(s, sample, time.time())
            if phrase := row.get("phrase"):
                before = deepcopy(s.get("phrases", {}).get(phrase))
                patterns.save(s, phrase, row["action"]["type"], time.time())
                s["undo"]["phrases"] = {phrase: before}
            learned = {}
            for alias in row.get("alias") or ():
                learned |= aliases.record(s, alias["phrase"], alias["item"], user, b.token) or {}
            if learned:
                s["undo"][aliases.TABLE] = learned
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
