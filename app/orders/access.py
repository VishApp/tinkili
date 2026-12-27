"""Shop authorization, transaction and revision checks shared by basket and order endpoints."""

import hashlib
from typing import Annotated

from fastapi import Depends, HTTPException

from app.platform import auth, invites
from app.shop.demo_catalogue import hydrate_demo_labels
from app.shop.domain import RuleError, start

from .lifecycle import OrderError, expire
from .metrics import history_incomplete


def _pickup(user: Annotated[auth.Principal, Depends(auth.identify)]):
    if not auth.pickup_merchant(user) and user.role != "shopper":
        raise HTTPException(403, "Pickup orders are unavailable for this shop.")
    return user


User = Annotated[auth.Principal, Depends(_pickup)]


def _buyer(user: User):
    if user.role == "owner":
        raise HTTPException(403, "Open your customer link in a separate browser.")
    return user


Buyer = Annotated[auth.Principal, Depends(_buyer)]


def transact(request, user, operation, *, related=None):
    def apply(s):
        invites.authorize(s, user)
        now = request.app.state.clock()
        if s is None:
            s = start(user.demo, now.date().isoformat(), user.store_key)
        elif user.demo:
            hydrate_demo_labels(s)
        s.setdefault("orders", {})
        s.setdefault("orderRequests", {})
        if "orderArchive" not in s:
            if history_incomplete(s):
                s["orderHistoryPartial"] = True
            s["orderArchive"] = {}
        expire(s, now)
        return s, operation(s, now)

    try:
        result = request.app.state.db.transact(user.shop_id, apply, related=related)
    except OrderError as exc:
        raise HTTPException(exc.status, str(exc)) from None
    except RuleError as exc:
        raise HTTPException(409, str(exc)) from None
    if isinstance(result, HTTPException):
        raise result
    return result


def check_revision(s, body, *, initial_read=False):
    if body.revision != s["revision"]:
        raise HTTPException(
            409,
            "The shop has changed. Refresh and review the latest details.",
            headers={"X-Tinkili-Refresh": "catalogue"} if initial_read else None,
        )


def owns(order, user):
    return order.get("buyer") == invites.digest(user.uid)


def session_id(user):
    return hashlib.sha256(f"{user.shop_id}|{user.uid}".encode()).hexdigest()[:24]
