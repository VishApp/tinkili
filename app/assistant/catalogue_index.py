"""Private, derived sqlite-vec indexes for authorized catalogue snapshots."""

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from threading import Lock

import numpy as np

from . import encoder, lexical, semantics, sizes
from .words import remove_label

_LOCKS = [Lock() for _ in range(16)]
_CACHE_LOCK = Lock()
_MATRICES = {}
RRF_K = 10
LEXICAL_WEIGHT = 0.1


def _batches(labels):
    if len(labels) <= 32:
        for start in range(0, len(labels), 16):
            yield from enumerate(encoder.embed_batch(labels[start : start + 16]), start)
        return
    # Group similarly sized inputs to reduce padding. Row IDs still refer to the caller's order.
    order = sorted(range(len(labels)), key=lambda i: len(labels[i]))

    def embed(indices):
        return zip(indices, encoder.embed_batch([labels[i] for i in indices]), strict=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for start in range(0, len(labels), 64):
            chunk = order[start : start + 64]
            for batch in pool.map(embed, [chunk[i : i + 16] for i in range(0, len(chunk), 16)]):
                yield from batch


def _affixes(rows):
    # Infer repeated packaging and maker text from the number of different neighbours.
    # This is only a projection for ranking. Never emit a stripped label as a SKU or alias.
    starts, ends = defaultdict(set), defaultdict(set)
    for parts in rows:
        for n in range(1, min(4, len(parts))):
            starts[parts[:n]].add(parts[n])
            ends[parts[-n:]].add(parts[-n - 1])
    return tuple(
        {a for a, adjacent in side.items() if len(adjacent) >= 10} for side in (starts, ends)
    )


def _family(parts, starts, ends):
    for n in range(min(3, len(parts) - 1), 0, -1):
        if parts[-n:] in ends:
            parts = parts[:-n]
            break
    for n in range(min(3, len(parts) - 1), 0, -1):
        if parts[:n] in starts:
            parts = parts[n:]
            break
    return re.sub(r"\s+\d+(?:[.,]\d+)?\s*[^\W\d_]{0,4}$", "", " ".join(parts))


@lru_cache(maxsize=2)
def _projection(owner, rows):
    words = [tuple(semantics.canonical(name).split()) for name, _, _ in rows]
    starts, ends = _affixes(words)
    families = defaultdict(list)
    labels = []
    for i, (name, aliases, terms) in enumerate(rows):
        label = _family(words[i], starts, ends) or name
        families[" ".join([label, *aliases[:3]])].append(i)
        labels.append(tuple(semantics.canonical(x) for x in (name, *aliases, *terms) if x))
    if len(families) == len(rows):
        return (
            tuple(name + " " + " ".join(aliases[:3]) for name, aliases, _ in rows),
            tuple((i,) for i in range(len(rows))),
            labels,
        )
    return tuple(families), tuple(families.values()), labels


def _lexical(text, labels):
    raw = semantics.canonical(text)
    terms = set(raw.split())
    exact = {}
    overlap = {}
    for i, names in enumerate(labels):
        for name in names:
            if name in raw and remove_label(raw, name)[1]:
                exact[i] = max(exact.get(i, 0), len(name))
            shared = len(terms.intersection(name.split()))
            if shared:
                overlap[i] = max(overlap.get(i, 0), shared)
    direct = sorted(exact, key=lambda i: (-exact[i], -overlap.get(i, 0), i))
    partial = sorted(overlap, key=lambda i: (-overlap[i], i))
    return direct, partial, overlap


def _diverse(rows, limit):
    """Leave the nearest head intact, then demote crowded regions of the local vector space."""
    ids, distances, embeddings = zip(*rows, strict=True)
    head = min(5, limit)
    if len(ids) <= limit:
        return list(ids)
    matrix = np.stack([np.frombuffer(v, dtype="<f4") for v in embeddings])
    similarities = matrix @ matrix.T
    # Cross-domain similarity local scaling uses the ten nearest neighbours other than self.
    k = min(10, len(ids) - 1)
    density = np.partition(similarities, -k - 1, axis=1)[:, -k - 1 :].sum(axis=1)
    density = (density - np.diag(similarities)) / k
    scores = 1 - np.asarray(distances) - 0.5 * density
    penalty = np.zeros(len(ids))
    result = []
    for i in range(limit):
        chosen = i if i < head else int(np.argmax(scores - 0.75 * penalty))
        result.append(ids[chosen])
        scores[chosen] = -np.inf
        np.maximum(penalty, similarities[chosen], out=penalty)
    return result


def _complete_match(text, labels, direct):
    # A second count or a long unmatched clause may describe another item.
    from .language import normalize

    rest = semantics.canonical(text)
    mentioned = 0
    for i in direct:
        for label in sorted(labels[i], key=len, reverse=True):
            if not any(c.isalpha() for c in label):
                continue
            rest, found = remove_label(rest, label)
            if found:
                mentioned += found
                break
    if not mentioned or len(rest.split()) > 4 * mentioned:
        return False
    return len(re.findall(r"\d+(?:[.,]\d+)?", normalize(rest))) <= mentioned


def _folder():
    default = (
        Path(tempfile.gettempdir()) / ("tinkili-vectors-" + str(os.getuid()))
        if os.getenv("K_SERVICE")
        else Path.home() / ".cache/tinkili/vectors"
    )
    folder = Path(os.getenv("TINKILI_VECTOR_DIR", default))
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise ValueError("Vector cache directory must be private.")
    return folder


def _key(label):
    return hashlib.sha256(label.encode()).digest()[:16]


def vectors(owner, labels):
    """Embeddings for labels, reusing those already stored for this scope.

    Rows are content-addressed by label, so a catalogue edit embeds only the changed labels.
    """
    scope = hashlib.sha256(json.dumps((encoder.REV, owner)).encode()).hexdigest()
    digest = hashlib.sha256(json.dumps((scope, labels), ensure_ascii=False).encode()).hexdigest()
    if (cached := _MATRICES.get(digest)) is not None:
        return cached
    folder = _folder()
    file = folder / (scope + ".sqlite")
    keys = [_key(label) for label in labels]
    with _LOCKS[int(scope[0], 16)]:
        with closing(sqlite3.connect(file, timeout=30)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS embeddings(k BLOB PRIMARY KEY, v BLOB NOT NULL)")
            stored = {}
            for start in range(0, len(keys), 900):
                chunk = keys[start : start + 900]
                stored.update(
                    db.execute(
                        "SELECT k,v FROM embeddings WHERE k IN (%s)" % ",".join("?" * len(chunk)),
                        chunk,
                    ).fetchall()
                )
            missing = sorted({i for i, k in enumerate(keys) if k not in stored})
            if missing:
                fresh = list(_batches([labels[i] for i in missing]))
                for j, v in fresh:
                    stored[keys[missing[j]]] = v.tobytes()
                db.executemany(
                    "INSERT OR IGNORE INTO embeddings(k,v) VALUES (?,?)",
                    ((keys[missing[j]], v.tobytes()) for j, v in fresh),
                )
                # Keep the store bounded to labels this scope still uses.
                if (
                    db.execute("SELECT count(*) FROM embeddings").fetchone()[0]
                    > 2 * len(keys) + 512
                ):
                    db.execute("CREATE TEMP TABLE live(k BLOB PRIMARY KEY)")
                    db.executemany("INSERT OR IGNORE INTO live VALUES (?)", ((k,) for k in keys))
                    db.execute("DELETE FROM embeddings WHERE k NOT IN (SELECT k FROM live)")
                db.commit()
        os.utime(file)
        prune(folder, file)
    matrix = np.frombuffer(b"".join(stored[k] for k in keys), dtype="<f4").reshape(len(keys), -1)
    with _CACHE_LOCK:
        _MATRICES[digest] = matrix
        while len(_MATRICES) > 8:
            _MATRICES.pop(next(iter(_MATRICES)))
    return matrix


def _dense(vector, matrix, limit):
    score = matrix @ vector
    k = min(4 * limit, len(score))
    top = np.argpartition(-score, k - 1)[:k] if k < len(score) else np.arange(len(score))
    return top[np.argsort(-score[top], kind="stable")], score


def search(vector, products, limit, owner, *, text=""):
    if not products or limit <= 0:
        return []
    rows = tuple(
        (p["name"], tuple(p.get("aliases", ())), tuple(p.get("labels", ()))) for p in products
    )
    labels, groups, original = _projection(owner, rows)
    lexical_hits = _lexical(text, original)
    direct, partial, overlap = lexical_hits
    # A literal match on a large catalogue should not wait for an entire cold vector build.
    if len(labels) > 256 and direct and _complete_match(text, original, direct):
        return list(dict.fromkeys([*direct, *partial]))[:limit]
    words = _lexicon(tuple(original))
    fuzzy, coverage = words.coverage(semantics.canonical(text)) if text else ({}, {})
    if vector is None:
        vector = encoder.embed(text)
    matrix = vectors(owner, labels)
    top, score = _dense(vector, matrix, limit)
    if len(labels) > 4 * limit:
        chosen = _diverse([(int(i), 1 - float(score[i]), matrix[i].tobytes()) for i in top], limit)
    else:
        chosen = [int(i) for i in top]
    return _fuse(text, products, groups, chosen, fuzzy, coverage, overlap, direct, limit)


def _fuse(text, products, groups, chosen, fuzzy, coverage, overlap, direct, limit):
    """Literal matches first, then dense families fused with word evidence and pack sizes."""
    # Cover different product families before spending slots on further variants.
    heads, tails = [], []
    for row in chosen:
        variants = sorted(groups[row], key=lambda i: (-fuzzy.get(i, 0), -overlap.get(i, 0)))
        heads.append(variants[0])
        tails.extend(variants[1:])
    fused = defaultdict(float)
    # Word evidence counts in proportion to the share of the request it explains.
    for i in sorted(fuzzy, key=lambda i: (-fuzzy[i], i))[: 4 * limit]:
        fused[i] += LEXICAL_WEIGHT * coverage[i]
    for rank, i in enumerate(dict.fromkeys([*heads, *tails])):
        fused[i] += 1 / (RRF_K + rank)
    if text and sizes.sizes(text):
        for i in fused:
            fused[i] *= 0.5 + 0.5 * sizes.compatibility(text, products[i]["name"])
    ordered = sorted(fused, key=lambda i: (-fused[i], i))
    return list(dict.fromkeys([*direct, *ordered]))[:limit]


@lru_cache(maxsize=4)
def _lexicon(labels):
    return lexical.Lexicon(labels)


def prune(folder, current):
    files = []
    for file in folder.glob("*.sqlite"):
        try:
            stat = file.stat()
            files.append((stat.st_mtime, stat.st_size, file))
        except FileNotFoundError:
            continue
    total = 0
    for n, (modified, size, file) in enumerate(sorted(files, reverse=True)):
        total += size
        if file != current and (
            n >= 128 or total > 96 * 1024 * 1024 or time.time() - modified > 86400
        ):
            file.unlink(missing_ok=True)
