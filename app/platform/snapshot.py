"""Atomic storage for large shop snapshots. Never publish a partially read ledger."""

import hashlib
import json
import zlib

from fastapi import HTTPException

MAX_BYTES = 950 * 1024
MAX_LOGICAL = 48 * 1024 * 1024
MAX_WRITE = 7 * 1024 * 1024
PREFIX = "!tinkili-shards-v1:"


def _full():
    raise HTTPException(507, "This shop is full. No changes were saved.")


def segmented(doc):
    return bool(doc and isinstance(doc["content"], str) and doc["content"].startswith(PREFIX))


def _key(shop, index):
    return f"segment-{shop}-{index}"


def encode(shop, doc):
    content = doc["content"]
    if not isinstance(content, str) or len(raw := content.encode()) <= MAX_BYTES:
        return {shop: doc}
    if len(raw) > MAX_LOGICAL:
        _full()
    # Partition collections independently, so editing stock needn't rewrite history.
    state = json.loads(content)
    header, parts = {}, {}
    descriptors = {}
    for name, value in state.items():
        if not isinstance(value, (dict, list)):
            header[name] = value
            continue
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
        if len(payload) <= 4096:
            header[name] = value
            continue
        packed = zlib.compress(payload, level=3)
        prefix = hashlib.sha256(name.encode()).hexdigest()
        names = []
        for n, offset in enumerate(range(0, len(packed), MAX_BYTES)):
            index = f"{prefix}-{n}"
            names.append(index)
            part = {"content": packed[offset:offset + MAX_BYTES]}
            if "expiresAt" in doc:
                part["expiresAt"] = doc["expiresAt"]
            parts[_key(shop, index)] = part
        descriptors[name] = [names, hashlib.sha256(payload).hexdigest()]
    manifest = PREFIX + json.dumps([header, descriptors], ensure_ascii=False, separators=(",", ":"))
    if len(manifest.encode()) > MAX_BYTES or len(parts) > 100:
        _full()
    if sum(len(part["content"]) for part in parts.values()) > MAX_WRITE:
        _full()
    return {shop: {**doc, "content": manifest}, **parts}


def decode(shop, root, read):
    if not segmented(root):
        return root, {shop: root}
    parts = {shop: root}
    try:
        state, descriptors = json.loads(root["content"][len(PREFIX):])
        remaining = MAX_LOGICAL
        for field, (names, digest) in descriptors.items():
            chunks = []
            for index in names:
                key = _key(shop, index)
                part = read(key)
                parts[key] = part
                chunks.append(part["content"])
            stream = zlib.decompressobj()
            raw = stream.decompress(b"".join(chunks), remaining + 1)
            remaining -= len(raw)
            if (
                remaining < 0 or not stream.eof or stream.unused_data
                or hashlib.sha256(raw).hexdigest() != digest
            ):
                raise ValueError
            state[field] = json.loads(raw)
        payload = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
        if len(payload.encode()) > MAX_LOGICAL:
            raise ValueError
        return {**root, "content": payload}, parts
    except (TypeError, KeyError, AttributeError, ValueError, zlib.error):
        raise HTTPException(503, "Shop data is incomplete. No changes were saved.") from None


def transaction(changes, keys, fn, read, related, administrative):
    originals = {}

    def logical(key):
        row, originals[key] = decode(key, read(key), read)
        return row

    updates, result = changes(keys, fn, logical, related, administrative)
    writes = []
    for key, old, new in updates:
        if old == new:
            continue
        before = originals[key]
        after = encode(key, new) if new else {}
        for part in before.keys() | after.keys():
            writes.append((part, before.get(part), after.get(part)))
    return writes, result
