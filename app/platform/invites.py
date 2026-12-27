import hmac
import secrets
import time
from hashlib import sha256
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.platform import activity, auth
from app.shop.domain import clean

router = APIRouter()
User = Annotated[auth.Principal, Depends(auth.identify)]


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def refused():
    return HTTPException(403, "This customer link is no longer available. Ask for a new link.")


def authorize(s, user):
    if user.role == "shopper":
        if not s or digest(user.uid) not in s.get("buyers", {}):
            raise refused()
        activity.identify(user.shop_id)


class Invite(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    storeName: str | None = Field(default=None, min_length=1, max_length=60)


class Join(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    token: str = Field(pattern=r"^(?:demo|owner)-[0-9a-f]{64}\.[a-zA-Z0-9_-]{43}$")


def merchant(user):
    if not auth.pickup_merchant(user):
        raise HTTPException(403, "Only the shopkeeper can invite a customer.")


@router.post("/api/invite")
def invite(request: Request, user: User, body: Invite | None = None):
    merchant(user)
    secret = secrets.token_urlsafe(32)
    name = body and body.storeName
    if name is not None:
        if user.demo:
            raise HTTPException(403, "Only an owner can set the public shop name.")
        try:
            name = clean(name, "shop name", 60)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None

    def issue(s):
        if not s:
            raise refused()
        if name:
            s["storeName"] = name
        s["invite"] = {"hash": digest(secret), "until": int(time.time()) + 600}
        return s, {"token": user.shop_id + "." + secret, "connected": len(s.get("buyers", {}))}

    return request.app.state.db.transact(user.shop_id, issue)


@router.post("/api/join")
def join(body: Join, request: Request, user: User):
    merchant(user)
    target, secret = body.token.split(".")
    if not user.demo or user.store_key != "lakshmi" or any(
        target == auth.branch(user, k).shop_id for k in auth.STORES
    ):
        raise HTTPException(409, "Open this link in a different browser or a private window.")

    def bind(s):
        data = (s or {}).get("invite", {})
        if not hmac.compare_digest(data.get("hash", ""), digest(secret)):
            raise refused()
        if data.get("until", 0) <= time.time():
            raise refused()
        s.pop("invite", None)
        buyers = s.setdefault("buyers", {})
        buyer_id = digest(user.uid)
        if buyer_id not in buyers:
            if len(buyers) >= 20:
                raise HTTPException(409, "This shop already has 20 connected customers.")
            previous = next(
                (o["customer"] for o in s.get("orders", {}).values() if o.get("buyer") == buyer_id),
                None,
            )
            if not previous:
                s["buyerSequence"] = s.get("buyerSequence", 0) + 1
            buyers[buyer_id] = previous or f"Guest {s['buyerSequence']}"
        return s, {"shopId": target}

    return request.app.state.db.transact(target, bind)


@router.post("/api/cancel-invite")
def cancel_invite(request: Request, user: User):
    merchant(user)

    def cancel(s):
        if not s:
            raise refused()
        s.pop("invite", None)
        return s, {"ok": True}

    return request.app.state.db.transact(user.shop_id, cancel)


@router.post("/api/disconnect")
def disconnect(request: Request, user: User):
    if user.role != "shopper":
        merchant(user)

    def clear(s):
        authorize(s, user)
        if not s:
            raise refused()
        if auth.pickup_merchant(user):
            s.pop("buyers", None)
            s.pop("invite", None)
        else:
            s["buyers"].pop(digest(user.uid))
        return s, {"ok": True}

    return request.app.state.db.transact(user.shop_id, clear)
