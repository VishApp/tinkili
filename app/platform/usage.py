"""Per-provider reservations and receipts in the existing, bounded daily account counters."""

import calendar
import json
import logging
import sqlite3
import time
from collections import defaultdict
from contextlib import closing, contextmanager
from contextvars import ContextVar
from datetime import timedelta

from fastapi import HTTPException

from app.platform import store

MODELS = {
    "speech-to-text": "saaras:v4",
    "text-to-speech": "bulbul:v4-flash",
    "translate": "sarvam-translate:v1",
    "v2/chat/completions": "sarvam-105b",
}
CURRENT = ContextVar("tinkili_provider", default=None)
RECEIPTS = ContextVar("tinkili_receipts", default=None)


def account_id(uid):
    return store._digest("tinkili:usage:" + uid)[:16]


def baseline(data):
    return data.get("lastReset") or {"calls": 0, "paise": 0}


class Meter:
    def __init__(self, path, kwargs):
        payload = kwargs.get("json") or kwargs.get("data") or {}
        model = MODELS.get(path)
        self.units = {"model": model if model and payload.get("model") == model else "unknown"}
        if path == "speech-to-text":
            # _wav strips ancillary chunks and sends a canonical 16 kHz mono clip.
            self.units["audioSeconds"] = (len(kwargs["files"]["file"][1]) - 44) / 32000
        elif path in ("translate", "text-to-speech"):
            self.units["characters"] = len(payload["input" if path == "translate" else "text"])
        self.outcome = {"status": "failed"}
        self.reservation = None

        from app.platform.activity import ACTIVE
        self.shop = (ACTIVE.get() or {}).get("shop")

    def reserve(self, row, uid, now, paise):
        data = (
            json.loads(row["usage"])
            if row and row.get("usage")
            else {"id": account_id(uid), "calls": []}
        )
        data["calls"].append(
            {
                **self.units,
                "at": now.isoformat(),
                "shop": self.shop,
                "sequence": (row["content"] if row else 0) + 1,
                "estimatedPaise": paise,
                "status": "pending",
            }
        )
        return json.dumps(data, separators=(",", ":")), len(data["calls"]) - 1

    def success(self, data):
        self.outcome["status"] = "success"
        receipt = data.get("usage")
        if isinstance(receipt, dict):
            counts = (receipt.get("prompt_tokens"), receipt.get("completion_tokens"))
            if all(type(n) is int and n >= 0 for n in counts):
                self.outcome.update(inputTokens=counts[0], outputTokens=counts[1], tokenReports=1)

                details = receipt.get("prompt_tokens_details")
                cached = details.get("cached_tokens") if isinstance(details, dict) else None
                if type(cached) is int and 0 <= cached <= counts[0]:
                    self.outcome["cachedTokens"] = cached

    def price(self, reserved):
        # Pay-as-you-go and 105B introductory rates. https://www.sarvam.ai/api-pricing
        result, units = self.outcome, self.units
        cost, basis = reserved, "reservation"
        if result["status"] == "success":
            if units["model"] == MODELS["v2/chat/completions"] and result.get("tokenReports"):
                cached = result.get("cachedTokens", 0)
                cost = (1000 * (result["inputTokens"] - cached) + 25 * cached
                        + 2500 * result["outputTokens"]) / 1_000_000
                basis = "reported_tokens"
            elif units["model"] == MODELS["speech-to-text"]:
                cost, basis = units["audioSeconds"] * 49 / 60, "audio_duration"
            elif units["model"] in (MODELS["translate"], MODELS["text-to-speech"]):
                cost, basis = units["characters"] / 5, "characters"
        result.update(estimatedPaise=round(cost, 6), reservedPaise=reserved, pricingBasis=basis)


@contextmanager
def measure(path, kwargs):
    meter = Meter(path, kwargs)
    token = CURRENT.set(meter)
    start = time.monotonic()
    try:
        yield meter
    finally:
        CURRENT.reset(token)
        if meter.reservation:
            from app.platform import activity

            db, key, index, counters, reserved = meter.reservation
            meter.price(reserved)
            activity.measured(meter.units, meter.outcome, time.monotonic() - start)
            receipt = (key, index, meter.outcome, counters)
            if (batch := RECEIPTS.get()) is not None:
                batch.append(receipt)
            else:
                flush(db, [receipt])


def flush(db, receipts):
    if not receipts:
        return
    keys = list(dict.fromkeys(k for user, _, _, counters in receipts for k in (user, *counters)))

    def complete(rows):
        docs = dict(zip(keys, rows, strict=True))
        for user, index, outcome, counters in receipts:
            row = docs[user]
            if not row or not row.get("usage"):
                continue
            data = json.loads(row["usage"])
            call = data["calls"][index]
            if call["status"] != "pending":
                continue
            delta = round(outcome["estimatedPaise"] - call["estimatedPaise"], 6)
            for key in counters:
                if counter := docs[key]:
                    docs[key] = {**counter, "content": round(counter["content"] + delta, 6)}
            for reset in [data.get("lastReset"), *data.get("resetHistory", [])]:
                if reset and call["sequence"] <= reset["calls"]:
                    reset["paise"] = round(reset["paise"] + delta, 6)
            call.update(outcome)
            docs[user] = {**row, "usage": json.dumps(data, separators=(",", ":"))}
        return list(docs.values()), None

    try:
        db._atomic(store.LIMITS, keys, complete)
    except Exception:
        # The estimate is durable. A lost receipt must stay pending, never become a success.
        logging.warning("Could not complete provider usage receipts")


def _records(db, dates, now, *, include_spend=False):
    if isinstance(db, store.SQLiteStore):
        with closing(sqlite3.connect(db.path, timeout=15)) as conn:
            yield from conn.execute(
                "SELECT key, content, usage FROM records WHERE bucket=? AND key>=? AND key<? "
                "AND (key LIKE '%-global%' OR key LIKE '%-user-%' OR key LIKE ?) "
                "AND (expires IS NULL OR expires>?) ORDER BY key",
                (store.LIMITS, dates[0], dates[-1] + ".",
                 dates[-1] + "-userSpend-%" if include_spend else None, now.timestamp()),
            )
        return
    from google.cloud.firestore_v1.base_query import And, FieldFilter, Or

    collection = db.db.collection(store.LIMITS)
    # Only today's allowance needs the adjacent userSpend range. Two disjunctions
    # per date stay within Firestore's limit of 30 and exclude network records.
    for start in range(0, len(dates), 15):
        filters = []
        for day in dates[start : start + 15]:
            upper = "-userSpend." if include_spend and day == dates[-1] else "-user."
            filters.append(And([
                FieldFilter("__name__", ">=", collection.document(f"{day}-global")),
                FieldFilter("__name__", "<", collection.document(f"{day}-global.")),
            ]))
            filters.append(
                And(
                    [
                        FieldFilter("__name__", ">=", collection.document(f"{day}-user-")),
                        FieldFilter("__name__", "<", collection.document(day + upper)),
                    ]
                )
            )
        for doc in collection.where(filter=Or(filters)).stream():
            row = doc.to_dict()
            if "expiresAt" not in row or row["expiresAt"] > now:
                yield doc.id, row["content"], row.get("usage")


def allowance(data, day, calls, paise):
    last = baseline(data)
    return {
        "day": day,
        "calls": calls - last["calls"],
        "paise": round(paise - last["paise"], 6),
        "resets": data.get("resetCount", 0),
        "lastResetAt": last.get("at"),
        "lastResetBy": last.get("actor"),
    }


def reset_account(db, account, day, calls, paise, resets, actor):
    now = store._now().astimezone(store.IST)
    if day != now.date().isoformat():
        raise HTTPException(409, "The day changed. Refresh Studio before resetting.")
    matches = [
        key for key, _, raw in _records(db, [day], now)
        if raw and key.startswith(day + "-user-") and json.loads(raw)["id"] == account
    ]
    if len(matches) != 1:
        raise HTTPException(409, "No unique account for today. Refresh Studio.")
    key = matches[0]

    def reset(rows):
        current = store._now().astimezone(store.IST)
        user, spend = rows
        if not user or not user.get("usage") or not spend or current.date().isoformat() != day:
            raise HTTPException(409, "Today’s account limit is unavailable. Refresh Studio.")
        data = json.loads(user["usage"])
        counter = allowance(data, day, user["content"], spend["content"])
        if data["id"] != account or (counter["calls"], counter["paise"], counter["resets"]) != (
            calls, paise, resets
        ):
            raise HTTPException(409, "Account usage changed. Refresh Studio and check again.")
        if calls <= 0 or paise <= 0:
            raise HTTPException(409, "This account already has its full allowance.")
        # Leave the cumulative counters and receipt indexes intact for late replies.
        data["lastReset"] = {
            "at": current.isoformat(), "actor": actor,
            "calls": user["content"], "paise": spend["content"],
        }
        data["resetCount"] = resets + 1
        data["resetHistory"] = [*data.get("resetHistory", [])[-29:], data["lastReset"]]
        raw = json.dumps(data, separators=(",", ":"))
        if len(raw.encode()) + store.UID_CALLS * 512 > store.MAX_BYTES:
            raise HTTPException(409, "This account’s daily usage log is full.")
        return [{**user, "usage": raw}, spend], allowance(data, day, user["content"], spend["content"])

    return db._atomic(store.LIMITS, [key, key.replace("-user-", "-userSpend-")], reset)


def _stats():
    return dict(
        estimatedPaise=0,
        calls=0,
        failed=0,
        pending=0,
        audioSeconds=0,
        characters=0,
        inputTokens=0,
        outputTokens=0,
        tokenReports=0,
    )


def _add(total, values):
    for key in _stats():
        total[key] += values.get(key, 0)
    total["estimatedPaise"] = round(total["estimatedPaise"], 6)


def _rank(rows):
    return sorted(rows, key=lambda row: (-row["estimatedPaise"], -row["calls"]))


def report(db, days=1):
    if type(days) is not int or days not in (1, 7, 30):
        raise HTTPException(422, "Choose today, 7 days or 30 days.")
    now = store._now().astimezone(store.IST)
    today = now.date()
    start = today - timedelta(days=days - 1)
    daily = {(start + timedelta(days=i)).isoformat(): _stats() for i in range(days)}
    totals = _stats()
    models, accounts, shops = defaultdict(_stats), defaultdict(_stats), defaultdict(_stats)
    visited, visitors = defaultdict(set), defaultdict(set)
    caps = defaultdict(lambda: {"calls": 0, "estimatedPaise": 0})
    account_count = 0
    since = None
    current_accounts, spend = {}, {}
    for key, amount, raw in _records(db, list(daily), now, include_spend=True):
        day = key[:10]
        if key[10:] == "-global":
            caps[day]["estimatedPaise"] = round(caps[day]["estimatedPaise"] + amount, 6)
        elif key.startswith("-global-", 10):
            caps[day]["estimatedPaise"] = round(caps[day]["estimatedPaise"] + amount - float(raw), 6)
        elif key.startswith("-userSpend-", 10):
            spend[key.split("-userSpend-")[1]] = amount
        elif key.startswith("-user-", 10):
            caps[day]["calls"] += amount
            account_count += int(day == str(today))
            if not raw:
                continue
            data = json.loads(raw)
            uid = data["id"]
            if day == str(today):
                current_accounts[key.split("-user-")[1]] = uid, amount, {
                    "lastReset": data.get("lastReset"), "resetCount": data.get("resetCount", 0)
                }
            for call in data["calls"]:
                at, shop = call["at"], call["shop"]
                since = min(since or at, at)
                accounts[uid]["lastSeen"] = max(accounts[uid].get("lastSeen", at), at)
                values = dict(
                    call,
                    calls=1,
                    failed=int(call["status"] == "failed"),
                    pending=int(call["status"] == "pending"),
                )
                for row in (daily[day], models[call["model"]], accounts[uid]):
                    _add(row, values)
                if shop:
                    visited[uid].add(shop)
                    visitors[shop].add(uid)
                    _add(shops[shop], values)

    for key, (uid, calls, state) in current_accounts.items():
        if key in spend and uid in accounts:
            accounts[uid]["allowance"] = allowance(state, str(today), calls, spend[key])

    unattributed = {"calls": 0, "estimatedPaise": 0}
    complete = []
    for day, row in daily.items():
        coverage = "metered" if since and day >= since[:10] else "unknown"
        if day in caps:
            for field, amount in caps[day].items():
                if amount != row[field]:
                    coverage = "partial"
                    unattributed[field] += max(0, amount - row[field])
                    row[field] = max(amount, row[field])
        row.update(date=day, coverage=coverage)
        _add(totals, row)
        if coverage == "metered" and since[:10] < day < str(today):
            complete.append(row["estimatedPaise"])
    used = daily[str(today)]["estimatedPaise"]
    month_days = calendar.monthrange(today.year, today.month)[1]
    return {
        "days": days,
        "asOf": now.isoformat(),
        "totals": totals,
        "daily": list(daily.values()),
        "budget": dict(
            dailyPaise=store.DAILY_PAISE,
            usedPaise=used,
            remainingPaise=max(0, round(store.DAILY_PAISE - used, 6)),
            shopPaise=store.SHOP_PAISE,
            accountCount=account_count,
            accountPaise=store.UID_PAISE,
            accountCalls=store.UID_CALLS,
            networkPaise=store.IP_PAISE,
            networkCalls=store.IP_CALLS,
        ),
        "models": _rank(dict(model=model, **row) for model, row in models.items()),
        "users": _rank(
            dict(id=uid, shops=len(visited[uid]), shopIds=sorted(visited[uid]), **row)
            for uid, row in accounts.items()
        ),
        "shops": _rank(
            dict(id=shop, users=len(visitors[shop]), **row) for shop, row in shops.items()
        ),
        "unattributed": unattributed,
        "meteringSince": since,
        "observedDays": len(complete),
        "projectedMonthlyPaise": round(sum(complete) * month_days / len(complete))
        if complete
        else None,
    }
