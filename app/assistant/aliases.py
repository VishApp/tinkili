"""Shop-scoped product nicknames learned only from an explicit choice the merchant then confirmed.

A model may suggest the words and candidates. Only the merchant's pick, followed by confirming the
resulting review, stores a mapping. Mappings never leave the shop document and never reach
customers. Each entry keeps its provenance and can be revoked.
"""

import base64
import hashlib
import hmac
import json
import re
import time
from datetime import datetime, timezone

from . import language
from .evidence import NEGATION
from .memory_key import signing_key
from .patterns import _UNSAFE

TABLE = "learnedAliases"
LIMIT = 300
CHOICE_TTL = 600


class ProductChoice(ValueError):
    """Ask the merchant which listed product the words meant. Never mutates anything."""

    def __init__(self, phrase, options, message):
        super().__init__(message)
        self.phrase = phrase
        self.options = options


def _norm(phrase):
    return language.normalize(phrase).strip(" ,.!?")


def reason_to_refuse(state, phrase, item):
    """None when the words may become a nickname for this product, else why not."""
    label = _norm(phrase)
    if not 2 <= len(label) <= 40 or not any(c.isalpha() for c in label) or len(label.split()) > 4:
        return "length"
    if any(c.isdigit() for c in label):
        return "number"
    if NEGATION.search(label) or _UNSAFE.search(label):
        return "unsafe"
    from .product_guide import _UNIT

    if label in _UNIT:
        return "unit"
    if item not in state.get("products", {}):
        return "product"
    for sku, p in state["products"].items():
        names = {_norm(x) for x in (p["name"], *p.get("aliases", ()), p.get("barcode") or "")}
        if label in names and sku != item:
            return "taken"
    for account in state.get("accounts", {}).values():
        if label in {_norm(x) for x in (account["name"], *account.get("aliases", ()))}:
            return "account"
    return None


def active(state):
    """Phrase -> product id for current mappings that no real name has since taken."""
    products = state.get("products", {})
    return {
        phrase: entry["item"]
        for phrase, entry in state.get(TABLE, {}).items()
        if entry.get("status") == "active"
        and entry["item"] in products
        and reason_to_refuse(state, phrase, entry["item"]) is None
    }


def extend(products, state):
    """Merchant-side product rows with learned phrases added as matching aliases."""
    learned = {}
    for phrase, item in active(state).items():
        learned.setdefault(item, []).append(phrase)
    if not learned:
        return products
    return [
        {**p, "aliases": [*p.get("aliases", ()), *learned[p["id"]]]} if p["id"] in learned else p
        for p in products
    ]


def _actor(user):
    return hashlib.sha256(f"{user.shop_id}:{user.uid}".encode()).hexdigest()[:12]


def record(state, phrase, item, user, request, now=None):
    """Store or reinforce a mapping after a confirmed review. Returns the undo entry."""
    if reason_to_refuse(state, phrase, item):
        return None
    now = now or time.time()
    stamp = datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds")
    table = state.setdefault(TABLE, {})
    label = _norm(phrase)
    previous = table.get(label)
    entry = dict(previous or {})
    if previous and previous["item"] == item and previous.get("status") == "active":
        entry["confirmations"] = previous.get("confirmations", 1) + 1
    else:
        replaced = list((previous or {}).get("replaced", []))
        if previous:
            replaced.append(
                dict(item=previous["item"], until=stamp, confirmations=previous.get("confirmations", 1))
            )
        entry = dict(item=item, confirmations=1, createdAt=stamp, replaced=replaced[-5:])
    entry.update(status="active", source="merchant-choice", by=_actor(user), role=user.role,
                 updatedAt=stamp, lastUsed=now, request=request)
    table[label] = entry
    if len(table) > LIMIT:
        oldest = min(table, key=lambda k: table[k].get("lastUsed", 0))
        table.pop(oldest)
    return {label: previous}


def revoke(state, phrase):
    table = state.get(TABLE, {})
    label = _norm(phrase)
    if label not in table:
        raise ValueError("That learned name isn't saved for this shop.")
    undo = state.get("undo")
    if isinstance(undo, dict) and label in undo.get(TABLE, {}):
        # Undo must never bring back a name the shopkeeper chose to forget.
        undo[TABLE][label] = None
    return {label: table.pop(label)}


def listing(state):
    products = state.get("products", {})
    return [
        dict(
            phrase=phrase,
            item=entry["item"],
            product=products.get(entry["item"], {}).get("name"),
            confirmations=entry.get("confirmations", 1),
            status=entry.get("status"),
            source=entry.get("source"),
            updatedAt=entry.get("updatedAt"),
            replaced=len(entry.get("replaced", [])),
        )
        for phrase, entry in sorted(state.get(TABLE, {}).items())
    ]


def _sign(body, key):
    return hmac.digest(signing_key(key).encode(), b"tinkili:choice:v1:" + body, "sha256")


def offer(user, text, phrase, options, key, now=None, earlier=()):
    """A signed, short-lived ticket that binds the choice to this shop, user and utterance.

    Earlier picks for the same words ride along, so a request with several new names converges.
    """
    body = json.dumps(
        dict(
            s=user.shop_id,
            u=user.uid,
            t=hashlib.sha256(text.strip().encode()).hexdigest(),
            p=phrase,
            o=list(options),
            k=[[a["phrase"], a["item"]] for a in earlier],
            e=int((now or time.time()) + CHOICE_TTL),
        ),
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()
    return (
        base64.urlsafe_b64encode(body).decode()
        + "."
        + base64.urlsafe_b64encode(_sign(body, key)).decode()
    )


def redeem(user, text, ticket, item, key, now=None):
    """Return every (phrase, item) the merchant chose for these words, or raise."""
    try:
        encoded, signature = ticket.split(".")
        body = base64.urlsafe_b64decode(encoded)
        if not hmac.compare_digest(base64.urlsafe_b64decode(signature), _sign(body, key)):
            raise ValueError
        data = json.loads(body)
    except (ValueError, TypeError, json.JSONDecodeError):
        raise ValueError("That choice has expired. Say the request again.") from None
    if (
        data["s"] != user.shop_id
        or data["u"] != user.uid
        or data["t"] != hashlib.sha256(text.strip().encode()).hexdigest()
        or data["e"] < (now or time.time())
        or item not in data["o"]
    ):
        raise ValueError("That choice has expired. Say the request again.")
    picks = [dict(phrase=p, item=i) for p, i in data.get("k", [])]
    return [*picks, dict(phrase=data["p"], item=item)]


def question(phrase, names, remember=True):
    shown = re.sub(r"\s+", " ", phrase).strip()
    if not remember:
        return f"Which product did you mean by “{shown}”?"
    return f"Which product did you mean by “{shown}”? Choose one and I’ll remember it for this shop."
