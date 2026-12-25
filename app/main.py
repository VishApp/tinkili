import json
import os
import re
import secrets
import time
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

from . import auth, language, store
from .answers import answer
from .domain import IST, RuleError, start, view
from .transactions import combine, execute

DIST = Path(__file__).resolve().parents[1] / "web" / "dist"
User = Annotated[auth.Principal, Depends(auth.identify)]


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
    if request.method == "POST":
        ceiling = 1_010_000 if path == "/api/voice" else 32_768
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
        if path != "/api/voice":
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
    response.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; "
        "form-action 'self'; img-src 'self' data: https://www.gstatic.com; "
        "style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
        "script-src 'self' https://www.google.com https://www.gstatic.com https://www.recaptcha.net https://apis.google.com; "
        "frame-src 'self' https://*.firebaseapp.com https://www.google.com https://recaptcha.google.com https://www.recaptcha.net; "
        "connect-src 'self' https://*.googleapis.com https://*.firebaseapp.com https://www.google.com https://www.recaptcha.net"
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


class Plan(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    revision: int = Field(ge=0)
    text: str | None = Field(None, max_length=2000)
    action: dict | None = None
    draft: dict | None = None
    lang: str = Field("en-IN", max_length=12)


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
        voice=bool(api_key()),
    )


def read(user, day):
    def get(s):
        if s is None:
            s = start(user.demo, day)
        return s, s

    return app.state.db.transact(user.shop_id, get)


def stale():
    raise HTTPException(409, "This review is out of date. Refresh and check the details again.")


def translate_plan(p, lang, user):
    if not api_key() or lang.split("-")[0] == "en":
        return p
    original = "\n".join([p["title"], *p["lines"]])
    try:
        text = language.translate(original, "en", lang, api_key(), charging(user))
        parts = text.splitlines()
        if len(parts) == 1 + len(p["lines"]) and all(x.strip() for x in parts):
            return {**p, "title": parts[0], "lines": parts[1:], "original": original}
    except (ValueError, HTTPException):
        pass
    return p


@app.get("/healthz")
def health():
    return {"ok": True}


@app.get("/api/config")
def settings():
    return auth.config()


@app.get("/api/shop")
def shop(user: User):
    day = now().date().isoformat()
    return present(read(user, day), user, day)


@app.post("/api/voice")
def voice(user: User, audio: UploadFile = File(...), lang: str = Form("en-IN", max_length=12)):
    if not api_key():
        raise HTTPException(503, "Voice isn’t configured. Type your command below.")
    try:
        text = language.transcribe(audio.file.read(1_000_000), lang, api_key(), charging(user))
        return {"text": text}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post("/api/plan")
def plan(b: Plan, user: User):
    if (b.text is None) == (b.action is None) or b.draft is not None and b.action is not None:
        raise HTTPException(422, "Send one command at a time.")
    day = now().date().isoformat()
    s = read(user, day)
    if s["revision"] != b.revision:
        stale()
    try:
        language._code(b.lang)
        if b.text is not None:
            public = view(s, day)
            action = language.interpret(
                b.text,
                b.lang,
                public["products"],
                public["accounts"],
                api_key(),
                charging(user),
            )
        else:
            action = b.action
        a = combine(s, action, b.draft)
        if a["type"] == "query":
            return translate_plan(answer(s, a, day), b.lang, user)
        if a["type"] == "clarify":
            raise RuleError(
                a.get("message")
                if isinstance(a.get("message"), str)
                else "Please check your entry."
            )
        if a["type"] == "sale":
            a.setdefault("method", "cash")
        title, lines = execute(deepcopy(s), a, day, user.demo)
    except (RuleError, ValueError) as exc:
        return translate_plan(
            dict(kind="clarify", title="Check the details", lines=[str(exc)]),
            b.lang,
            user,
        )
    token = secrets.token_urlsafe(24)
    review = dict(kind="review", title=title, lines=lines, token=token, action=a)
    review = translate_plan(review, b.lang, user)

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
def confirm(b: Confirm, user: User):
    def apply(s):
        current = now()
        day = current.date().isoformat()
        if s is None:
            stale()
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

    return app.state.db.transact(user.shop_id, apply)


if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="counter")
