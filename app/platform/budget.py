"""Grant small slices of daily headroom to shards. Reclaim unused grants at the cap."""

from datetime import timedelta

from fastapi import HTTPException

SHARDS = 16
BLOCK_PAISE = 100


class Refill(Exception):
    pass


def reserve(db, bucket, keys, fn, daily, expiry):
    # The shared row includes the legacy spend plus issued grants. Normal charges
    # and refunds only touch one shard, never the shared pool.
    def local(rows):
        grant = float((rows[0] or {}).get("usage", 0))
        docs, index = fn(rows)
        if docs[0]["content"] > grant:
            raise Refill
        docs[0]["usage"] = str(grant)
        return docs, index

    try:
        return db._atomic(bucket, keys, local)
    except Refill:
        pass

    pool = keys[0].rsplit("-", 1)[0]
    peers = [f"{pool}-{i:02}" for i in range(SHARDS) if f"{pool}-{i:02}" != keys[0]]

    def refill(rows):
        shared = rows[0]
        docs, index = fn(rows[1:len(keys) + 1])
        siblings = rows[len(keys) + 1:]
        grant = float((rows[1] or {}).get("usage", 0))
        allocated = (shared or {}).get("content", 0)
        needed = round(docs[0]["content"] - grant, 6)
        if needed > round(daily - allocated, 6):
            if not siblings:
                raise Refill
            for i, row in enumerate(siblings):
                if row:
                    allocated = round(allocated - float(row["usage"]) + row["content"], 6)
                    siblings[i] = {**row, "usage": str(row["content"])}
        if needed > round(daily - allocated, 6):
            raise HTTPException(
                429, "This request exceeds today’s AI limit for Tinkili. "
                "You can still type simple requests or use the buttons. The limit resets at midnight IST.",
                headers={"X-Tinkili-Limit": "service", "Retry-After": str(expiry[1])},
            )
        issued = max(0, min(max(BLOCK_PAISE, needed), daily - allocated)) if needed > 0 else 0
        docs[0]["usage"] = str(round(grant + issued, 6))
        shared = {"content": round(allocated + issued, 6), "expiresAt": expiry[0] + timedelta(days=29)}
        return [shared, *docs, *siblings], index

    # Serialize refills on the pool only. Read all peers only at the ceiling.
    try:
        return db._atomic(bucket, [pool, *keys], refill)
    except Refill:
        return db._atomic(bucket, [pool, *keys, *peers], refill)
