"""Separate private Cloud Run entrypoint. Never mounted by the shop API."""

import os
from contextlib import asynccontextmanager
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Annotated

import cachecontrol
import requests
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from google.auth import exceptions
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from pydantic import BaseModel, ConfigDict, Field

from app.assistant import learning
from app.platform import activity, administration, store, usage

DIST = Path(__file__).resolve().parents[1] / "web" / "dist"


@asynccontextmanager
async def lifespan(app):
    if os.getenv("K_SERVICE") != "tinkili-studio" or os.getenv("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Use the private Studio service.")
    from google.cloud import firestore

    client = firestore.Client(project=os.environ["GOOGLE_CLOUD_PROJECT"])
    app.state.db = store.FirestoreStore(client)
    try:
        yield
    finally:
        client.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@lru_cache(maxsize=1)
def _certs():
    return GoogleRequest(session=cachecontrol.CacheControl(requests.Session()))


def operator(request: Request):
    if request.headers.get("x-tinkili-studio") != "1":
        raise HTTPException(403, "Open Studio directly.")
    if request.headers.get("sec-fetch-site") not in (None, "same-origin"):
        raise HTTPException(403, "Open Studio directly.")
    # Cloud Run consumes the IAM credential. The launcher supplies a separate signed proof.
    token = request.headers.get("x-tinkili-operator", "")
    audience = os.environ.get("STUDIO_AUDIENCE")
    allowed = os.environ.get("STUDIO_OPERATOR")
    if not audience or not allowed or not token:
        raise HTTPException(401, "Sign in to Studio.")
    try:
        claims = id_token.verify_oauth2_token(token, _certs(), audience=audience)
    except (ValueError, exceptions.GoogleAuthError, requests.RequestException):
        raise HTTPException(403, "Administrator access required.") from None
    subject = claims.get("sub")
    if not subject or claims.get("email_verified") is not True:
        raise HTTPException(403, "Administrator access required.")
    actor = sha256(subject.encode()).hexdigest()
    if actor != allowed:
        raise HTTPException(403, "Administrator access required.")
    return "op-" + actor[:12]


Operator = Annotated[str, Depends(operator)]


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 4 or int(size) > 1024:
            return JSONResponse({"detail": "Invalid request size."}, status_code=413)
        if request.headers.get("content-type") != "application/json":
            return JSONResponse({"detail": "Send JSON."}, status_code=415)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
    )
    return response


class Status(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    id: str
    suspended: bool
    version: int = Field(ge=0)
    reason: str


@app.get("/api/studio/shops")
def shops(actor: Operator, cursor: str | None = None):
    return administration.list_shops(app.state.db, cursor, limit=40)


@app.get("/api/studio/learning")
def learning_summary(actor: Operator, shop: str):
    return administration.learning_summary(app.state.db, shop)


@app.post("/api/studio/status")
def change(payload: Status, actor: Operator):
    return administration.set_suspended(
        app.state.db, payload.id, payload.suspended, payload.version, payload.reason, actor
    )


class RuleChange(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    shop: str
    id: str
    status: str
    topic: str | None = None


@app.get("/api/studio/rules")
def rules(actor: Operator, shop: str):
    return learning.list_rules(app.state.db, shop)


@app.post("/api/studio/rules")
def change_rule(payload: RuleChange, actor: Operator):
    return learning.moderate(app.state.db, payload.shop, payload.id, payload.status, actor, payload.topic)


@app.get("/api/studio/usage")
def usage_report(actor: Operator, days: int = 1):
    return usage.report(app.state.db, days=days)


class AccountReset(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    id: str = Field(pattern=r"^[0-9a-f]{16}$")
    day: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    calls: int = Field(ge=0)
    paise: float = Field(ge=0, allow_inf_nan=False)
    resets: int = Field(ge=0)


@app.post("/api/studio/usage/reset")
def reset_limit(payload: AccountReset, actor: Operator):
    return usage.reset_account(
        app.state.db, payload.id, payload.day, payload.calls, payload.paise, payload.resets, actor
    )


@app.get("/api/studio/activity")
def events(actor: Operator, shop: str | None = None, days: int = 1, cursor: str | None = None):
    if shop is not None and not administration.SHOP_ID.fullmatch(shop):
        raise HTTPException(422, "Choose a valid shop.")
    rows = activity.recent(app.state.db, shop, days=days, cursor=cursor, limit=201)
    return {"events": rows[:200], "nextCursor": rows[199]["id"] if len(rows) > 200 else None}


@app.get("/api/studio/requests")
def requests_report(actor: Operator, days: int = 1, cursor: str | None = None):
    fields = ("id", "requestAt", "endpoint", "status", "ms", "outcome", "providers",
              "estimatedPaise", "calls")
    rows = activity.recent(app.state.db, requests=True, days=days, cursor=cursor, limit=201)
    return {"requests": [{k: row[k] for k in fields if k in row} for row in rows[:200]],
            "nextCursor": rows[199]["id"] if len(rows) > 200 else None}


@app.get("/")
def index():
    return FileResponse(DIST / "studio.html")


@app.get("/tinkili.svg")
def icon():
    return FileResponse(DIST / "tinkili.svg")


if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
