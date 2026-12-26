"""A shopper may propose basket lines but cannot issue counter commands."""

import os
import re

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from app.assistant import language
from app.platform import activity, auth, store
from app.shop.locations import STORES

from . import access, lifecycle, views
from .schemas import Basket, Strict

router = APIRouter()


class ShoppingList(Strict):
    text: str = Field(min_length=1, max_length=2000)
    lang: str = Field(min_length=2, max_length=12)


class Entry(ShoppingList):
    revision: int = Field(ge=0)


def _shopping_text(raw):
    text = " ".join(raw.strip(" .!।").split())
    if re.match(r"^(?:can i get|can you add|could you add) ", text, re.I) or text.endswith("തരാമോ?"):
        text = text.removesuffix("?")
    text = re.sub(
        r"^(?:please |pls )?(?:i need|i want|i would like|i['’]d like|give me|can i get|"
        r"can you add|could you add|add to my basket|mujhe|mujhko|मुझे|मुझको|എനിക്ക്) ",
        "",
        text,
        flags=re.I,
    )
    text = re.sub(
        r" (?:to (?:my|the) (?:cart|basket)|please|de do|dijiye|chahiye|चाहिए|दीजिए|दे दो|വേണം|തരൂ|തരാമോ)$",
        "",
        text,
        flags=re.I,
    )
    text = re.sub(r"(?<!\S)(?:पैकेट|പാക്കറ്റ്|പാക്കറ്റുകൾ)(?!\S)", "packet", text)
    labels = {
        "പാലും": "പാൽ",
        "ബ്രെഡും": "ബ്രെഡ്",
        "ബ്രഡും": "ബ്രെഡ്",
        "മുട്ടയും": "മുട്ട",
        "അരിയും": "അരി",
        "ചായയും": "ചായ",
        "ബ്രഡ്": "ബ്രെഡ്",
    }
    return re.sub(r"(?<!\S)(" + "|".join(labels) + r")(?=[ ,]|$)", lambda m: labels[m[0]], text)


def _interpret(body, request, user, products):
    activity.language(body.lang)
    hint = "Check each item and quantity."
    if products:
        hint += " Try “1 " + products[0]["name"] + "”."
    text = _shopping_text(body.text)
    if not text or "?" in text:
        raise HTTPException(422, hint)
    try:
        action = language.interpret(
            text,
            "hi-IN" if body.lang == "hinglish" else body.lang,
            products,
            [],
            os.environ.get("SARVAM_API_KEY", "").strip(),
            lambda amount: request.app.state.db.charge(user.uid, user.ip, amount),
        )
        if action.get("type") != "sale" or set(action) != {"type", "items"}:
            raise HTTPException(422, hint)
        lines = Basket(revision=0, items=action["items"]).model_dump()["items"]
        keys = {line["item"] for line in lines}
        if len(keys) != len(lines) or not keys <= {p["id"] for p in products}:
            raise HTTPException(422, hint)
        return lines
    except ValueError:
        raise HTTPException(422, hint) from None


@router.post("/api/basket")
def basket(body: Entry, request: Request, user: access.User):
    def catalogue(s, now):
        access.check_revision(s, body, initial_read=True)
        return [{k: p[k] for k in ("id", "name", "unit")} for p in s["products"].values()]

    products = access.transact(request, user, catalogue)
    lines = _interpret(body, request, user, products)

    def validate(s, now):
        access.check_revision(s, body)
        lifecycle.quote_items(s, lines, now)
        return {"items": lines}

    return access.transact(request, user, validate)


@router.get("/api/stores")
def stores(request: Request, user: access.User):
    def listing(s, now):
        mine = [o for o in s["orders"].values() if access.owns(o, user)]
        result = {
            "products": views.public_products(s, now),
            "active": sum(o["status"] not in lifecycle.TERMINAL for o in mine),
        }
        last = max(
            (o for o in mine if o["status"] == "completed"),
            key=lambda o: o["completedAt"],
            default=None,
        )
        if last:
            result["lastPickup"] = {
                "at": last["completedAt"],
                "items": [
                    {k: row[k] for k in ("item", "name", "unit", "qty")} for row in last["items"]
                ],
            }
        return result

    result = []
    for key, name in STORES.items():
        branch = auth.branch(user, key)
        try:
            info = access.transact(request, branch, listing)
        except store.ShopSuspended:
            continue
        result.append(dict(key=key, name=name, sessionId=access.session_id(branch), **info))
    return result


@router.post("/api/stores/list")
def compare_list(body: ShoppingList, request: Request, user: access.User):
    directory = stores(request, user)
    # A shop can rename a seeded SKU or change its unit. Never price those as interchangeable.
    identities = dict.fromkeys(
        (p["id"], p["name"], p["unit"]) for shop in directory for p in shop["products"]
    )
    refs = {f"p{i}": product for i, product in enumerate(identities)}
    catalogue = [dict(id=ref, name=name, unit=unit) for ref, (_, name, unit) in refs.items()]
    parsed = _interpret(body, request, user, catalogue)
    items = []
    for row in parsed:
        sku, name, unit = refs[row["item"]]
        items.append(dict(item=sku, name=name, unit=unit, qty=row["qty"]))
    return {"items": items, "stores": directory}
