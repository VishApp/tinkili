"""Each turn uses a private sqlite-vec index rebuilt from current, authorized data."""

import base64
import sqlite3
import time
from collections import defaultdict
from contextlib import closing

import numpy as np
import sqlite_vec

from app.shop import graph

from . import encoder, patterns, semantics

LIMIT = 24
TTL = 30 * 86400


def scope(user, key):
    return patterns.digest(key, encoder.REV, user.shop_id, user.uid, user.role)


def neighbors(vector, rows, limit):
    if not rows:
        return []
    with closing(sqlite3.connect(":memory:")) as db:
        db.enable_load_extension(True)
        try:
            sqlite_vec.load(db)
        finally:
            db.enable_load_extension(False)
        db.execute(
            "CREATE VIRTUAL TABLE vectors USING vec0(embedding float[384] distance_metric=cosine)"
        )
        db.executemany(
            "INSERT INTO vectors(rowid,embedding) VALUES (?,?)",
            ((i, v.tobytes()) for i, v in enumerate(rows)),
        )
        return [
            (i, 1 - distance)
            for i, distance in db.execute(
                "SELECT rowid,distance FROM vectors WHERE embedding MATCH ? AND k=? ORDER BY distance",
                (vector.tobytes(), min(limit, len(rows))),
            )
        ]


def train(state, sample, now):
    """Fit a bounded nearest-centroid intent classifier only on confirmed operations."""
    table = state.setdefault("intentModels", {})
    owner = sample["owner"]
    old = table.get(owner)
    examples = [e for e in (old or {}).get("examples", []) if e["until"] > now]
    examples = [*examples[-(LIMIT - 1) :], {**sample["example"], "until": int(now) + TTL}]
    state["undo"]["intentModels"] = {owner: old}
    if not old and len(table) >= 8:
        discard = min(table, key=lambda k: table[k]["examples"][-1]["until"])
        state["undo"]["intentModels"][discard] = table.pop(discard)
    table[owner] = {"examples": examples, "generation": (old or {}).get("generation", 0) + 1}


def sample(owner, vector, intent):
    if intent not in {"sale", "buy", "receive"}:
        return None
    data = base64.b64encode(np.rint(vector * 256).clip(-127, 127).astype("int8")).decode()
    return {"owner": owner, "example": {"label": intent, "embedding": data}}


def predict(model, vector):
    groups = defaultdict(list)
    for example in model.get("examples", []):
        if example["until"] > time.time():
            groups[example["label"]].append(
                np.frombuffer(base64.b64decode(example["embedding"]), dtype=np.int8)
            )
    labels = list(groups)
    centroids = [np.mean(groups[label], axis=0).astype("<f4") for label in labels]
    best = neighbors(vector, centroids, 2)
    if not best or best[0][1] < 0.62 or len(best) > 1 and best[0][1] - best[1][1] < 0.10:
        return None
    return {"intent": labels[best[0][0]], "similarity": round(best[0][1], 3)}


def shortlist(text, products, vector=None):
    if vector is None:
        vector = encoder.embed(text)
    embeddings = [
        encoder.embed(p["name"] + " " + " ".join(p.get("aliases", [])[:3]), catalogue=True)
        for p in products
    ]
    hits = neighbors(vector, embeddings, 12)
    ranked = [products[i] for i, _ in hits]
    lexical = semantics.candidates(text, products)
    return list({p["id"]: p for p in [*lexical[:2], *ranked, *lexical]}.values())[:32]


def retrieve(text, products, shop, owner):
    vector = encoder.embed(text)
    items = shortlist(text, products, vector)
    selected = {p["id"]: p for p in products}
    # Use relationships for local expansion. No private transaction counts go to the provider.
    edges = graph.subgraph(shop, selected)
    linked = [
        selected[k]
        for p in items[:3]
        for k in edges[p["id"]].get("boughtTogether", {})
        if k in selected and selected[k] not in items
    ]
    items = [*items, *linked[:3]]
    hint = predict(shop.get("intentModels", {}).get(owner, {}), vector)
    return vector, items, hint
