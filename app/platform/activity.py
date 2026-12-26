"""Short-lived operational events. No utterances, financial values or customer identifiers."""

import json
import logging
import re
import sqlite3
import time
from contextlib import closing
from contextvars import ContextVar
from datetime import timedelta
from uuid import uuid4

from fastapi.routing import APIRoute
from starlette.background import BackgroundTask

from app.platform import store, usage

COLLECTION = "tinkili_activity"
WINDOW = timedelta(hours=24)
STAGES = {
    "/api/voice": "voice",
    "/api/plan": "plan",
    "/api/pickup-preview": "plan",
    "/api/listen": "listen",
    "/api/confirm": "confirm",
    "/api/basket": "basket",
    "/api/stores/list": "basket",
}
SOURCES = {
    "orders": "order_placed order_packed order_collected order_delivery order_queue order_ready order_to_pack order_packing",
    "ledger": "units revenue today profit top slow credit pickups payment sale undo items_sold bills method average_bill margin collected units_total",
    "inventory": "stock restock expiry watch buy list receive inventory out unsold stock_value",
    "catalogue": "product price basket",
    "counter": "advice requests help request credit_request promise resolve_credit shared pickup reset",
}
ACTIVE = ContextVar("tinkili_activity", default=None)


def identify(shop):
    if (event := ACTIVE.get()) is not None and re.fullmatch(r"(?:demo|owner)-[a-f0-9]{64}", shop):
        event["shop"] = shop


def intent(name):
    if (event := ACTIVE.get()) is None:
        return
    if name in ("cash", "upi", "online", "credit_sales"):
        name = "method"
    for source, choices in SOURCES.items():
        if name in choices.split():
            event.update(intent=name, source=source)
            return


def result(kind):
    if (event := ACTIVE.get()) is not None and kind in (
        "answer", "review", "clarify", "choice", "guide"):
        event["outcome"] = kind
        if kind == "clarify" and event["intent"] == "units":
            event["source"] = "catalogue"


def language(code):
    if (event := ACTIVE.get()) is not None and code and re.fullmatch(r"[a-z]{2,3}(-IN)?", code):
        event["language"] = code


def route(name):
    if (event := ACTIVE.get()) is not None and name in ("model", "local", "remembered"):
        event["route"] = name


def prior(kind):
    if (event := ACTIVE.get()) is not None and kind in (
        *SOURCES["orders"].split(),
        "units", "sales", "inventory", "restock", "stock", "items_sold", "top",
        "slow", "unsold", "out", "profit", "bills", "method", "credit",
    ):
        event["context"] = kind


def provider(paise):
    if (event := ACTIVE.get()) is not None:
        event["estimatedPaise"] += paise
        event["calls"] += 1


def measured(units, outcome, elapsed):
    if (event := ACTIVE.get()) is not None:
        # Both dictionaries are built by Meter from allowlisted metadata only.
        event.setdefault("providers", []).append({**units, **outcome, "ms": round(elapsed * 1000)})


def _endpoint(request, event):
    route = request.scope.get("route")
    if not event.get("shop") or not isinstance(route, APIRoute) or request.method not in route.methods:
        return False
    # Never retain raw URLs, path values, query strings or user-supplied headers.
    event["endpoint"] = f"{request.method} {route.path}"
    return True


async def monitor(request, call_next):
    path = request.url.path
    if not path.startswith("/api/") or path == "/api/health":
        return await call_next(request)
    stage = STAGES.get(path) if request.method == "POST" else None
    start = time.monotonic()
    event = dict(
        id=uuid4().hex, stage=stage, outcome="success", context=None, intent=None,
        language=None, source="audio" if stage in ("voice", "listen") else None,
        calls=0, estimatedPaise=0,
    )
    token = ACTIVE.set(event)
    receipts = []
    batch = usage.RECEIPTS.set(receipts)
    try:
        if stage == "basket":
            intent("basket")
        response = await call_next(request)
    except Exception:
        if _endpoint(request, event) or receipts:
            finish(event, 500, start)
            await BackgroundTask(_complete, request.app.state.db, event, receipts)()
        raise
    finally:
        ACTIVE.reset(token)
        usage.RECEIPTS.reset(batch)
    if _endpoint(request, event) or receipts:
        finish(event, response.status_code, start)
        response.headers["X-Tinkili-Event"] = event["id"]
        response.background = BackgroundTask(_complete, request.app.state.db, event, receipts)
    return response


def finish(event, status, start):
    if status >= 400:
        event["outcome"] = "limited" if status == 429 else "error"
    event.update(ms=round((time.monotonic() - start) * 1000), status=status,
                 requestAt=store._now().isoformat())
    # Keep separate indexed windows so polling and photos never evict agent history.
    if event.get("stage") and event.get("shop"):
        event["at"] = event["requestAt"]


def _complete(db, event, receipts):
    usage.flush(db, receipts)
    if event.get("endpoint"):
        _write(db, event)


def _write(db, event):
    try:
        expiry = store._now() + WINDOW
        if isinstance(db, store.SQLiteStore):
            with db._write() as conn:
                conn.execute(
                    "INSERT INTO records (bucket,key,content,expires) VALUES (?, ?, ?, ?)",
                    (COLLECTION, event["id"], json.dumps(event), expiry.timestamp()),
                )
        else:
            db.db.collection(COLLECTION).document(event["id"]).create(
                {**event, "expiresAt": expiry}, retry=None, timeout=3
            )
    except Exception:
        logging.warning("Studio activity write failed for event %s", event["id"])


def recent(db, shop=None, *, requests=False):
    field = "requestAt" if requests else "at"
    cutoff = (store._now() - WINDOW).isoformat()
    if isinstance(db, store.SQLiteStore):
        query = f"SELECT content FROM records WHERE bucket=? AND json_extract(content,'$.{field}')>?"
        params = [COLLECTION, cutoff]
        if shop:
            query += " AND json_extract(content,'$.shop')=?"
            params.append(shop)
        query += f" ORDER BY json_extract(content,'$.{field}') DESC LIMIT 200"
        with closing(sqlite3.connect(db.path)) as conn:
            return [json.loads(row[0]) for row in conn.execute(query, params)]
    from google.cloud.firestore_v1.base_query import FieldFilter

    query = db.db.collection(COLLECTION).where(filter=FieldFilter(field, ">", cutoff))
    if shop:
        query = query.where(filter=FieldFilter("shop", "==", shop))
    rows = query.order_by(field, direction="DESCENDING").limit(200).stream()
    return [{k: v for k, v in doc.to_dict().items() if k != "expiresAt"} for doc in rows]
