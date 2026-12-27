"""A shopper may propose basket lines but cannot issue counter commands."""

import os

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from app.assistant import language, patterns, semantics
from app.platform import activity, auth, store
from app.shop.locations import STORES, product_labels

from . import access, lifecycle, semantic_basket, views, wording
from .customer_intent import shopping_text
from .schemas import Basket, Strict

router = APIRouter()


class ShoppingList(Strict):
    text: str = Field(min_length=1, max_length=2000)
    lang: str = Field(min_length=2, max_length=12)


class Entry(ShoppingList):
    revision: int = Field(ge=0)


def _interpret(body, request, user, products, rules, refs=None):
    activity.language(body.lang)
    activity.route("local")
    hint = "Check each item and quantity."
    if products:
        hint += " Try “1 " + products[0]["name"] + "”."
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    candidate = None

    def resolve():
        nonlocal candidate
        catalogue = products
        if refs is not None:
            catalogue = [{**p, "sku": refs[p["id"]][0]} for p in products]
        binding = patterns.bind(
            text, catalogue, user, key, body.lang, "market" if refs is not None else "basket"
        )
        if not binding:
            return None
        if binding.recall(rules, ("basket",)):
            activity.route("remembered")
        elif patterns.classify(text, binding, ("basket",), key, charge):
            candidate = binding.fingerprint
        else:
            raise HTTPException(422, hint)
        return binding.action("basket")

    def charge(amount):
        activity.route("model")
        request.app.state.db.charge(user.uid, user.ip, amount)

    try:
        if semantics.enabled(key):
            proposed, candidate = semantic_basket.interpret(
                body.text, body.lang, products, user, rules, refs, key, charge
            )
        else:
            text = shopping_text(body.text, products)
            if not text:
                raise HTTPException(422, hint)
            action = language.interpret(
                text,
                "hi-IN" if body.lang == "hinglish" else body.lang,
                products,
                [],
                key,
                charge,
                **({"operation_resolver": resolve} if key else {}),
            )
            if action.get("type") != "sale" or set(action) != {"type", "items"}:
                raise HTTPException(422, hint)
            proposed = action["items"]
        lines = Basket(revision=0, items=proposed).model_dump()["items"]
        keys = {line["item"] for line in lines}
        if len(keys) != len(lines) or not keys <= {p["id"] for p in products}:
            raise HTTPException(422, hint)
        return lines, candidate
    except ValueError:
        raise HTTPException(422, hint) from None


@router.post("/api/basket")
def basket(body: Entry, request: Request, user: access.Buyer):
    def catalogue(s, now):
        access.check_revision(s, body, initial_read=True)
        products = [
            dict(id=p["id"], name=p["name"], unit=p["unit"], labels=product_labels(p))
            for p in s["products"].values()
        ]
        return products, s.get("phrases", {})

    products, rules = access.transact(request, user, catalogue)
    lines, candidate = _interpret(body, request, user, products, rules)

    def validate(s, now):
        access.check_revision(s, body)
        quote = lifecycle.quote_items(s, lines, now)
        response = {"items": lines}
        if candidate:
            response["wording"] = wording.issue(
                os.environ["SARVAM_API_KEY"].strip(), user, quote["items"][0], candidate
            )
        return response

    return access.transact(request, user, validate)


@router.get("/api/stores")
def stores(request: Request, user: access.User):
    return _directory(request, user)[0]


def _directory(request, user):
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
        return result, s.get("phrases", {})

    result, rules = [], {}
    for key, name in STORES.items():
        branch = auth.branch(user, key)
        try:
            info, known = access.transact(request, branch, listing)
        except store.ShopSuspended:
            continue
        result.append(dict(key=key, name=name, sessionId=access.session_id(branch), **info))
        for fingerprint, rule in known.items():
            if rule["intent"] == "basket" and rule["until"] > rules.get(fingerprint, {}).get(
                "until", 0
            ):
                rules[fingerprint] = rule
    return result, rules


@router.post("/api/stores/list")
def compare_list(body: ShoppingList, request: Request, user: access.User):
    directory, rules = _directory(request, user)
    # A shop can rename a seeded SKU or change its unit. Never price those as interchangeable.
    identities = {
        (p["id"], p["name"], p["unit"]): p.get("labels", [])
        for shop in directory
        for p in shop["products"]
    }
    refs = {f"p{i}": product for i, product in enumerate(identities)}
    catalogue = [
        dict(id=ref, name=name, unit=unit, labels=identities[sku, name, unit])
        for ref, (sku, name, unit) in refs.items()
    ]
    parsed, candidate = _interpret(body, request, user, catalogue, rules, refs)
    items = []
    for row in parsed:
        sku, name, unit = refs[row["item"]]
        items.append(dict(item=sku, name=name, unit=unit, qty=row["qty"]))
    response = {"items": items, "stores": directory}
    if candidate:
        line = items[0]
        response["wording"] = {
            shop["key"]: wording.issue(
                os.environ["SARVAM_API_KEY"].strip(),
                auth.branch(user, shop["key"]),
                line,
                candidate,
            )
            for shop in directory
            if any(
                (p["id"], p["name"], p["unit"]) == (line["item"], line["name"], line["unit"])
                and p["qty"] >= line["qty"]
                for p in shop["products"]
            )
        }
    return response
