"""Pinned multilingual sentence encoder. Download only during installation, never on a turn."""

import hashlib
import os
from pathlib import Path
from threading import BoundedSemaphore, Lock
from urllib.request import urlopen

ROOT = Path(os.environ.get("TINKILI_MODEL_DIR", Path.home() / ".cache/tinkili/minilm-v1"))
MODEL = "Xenova/paraphrase-multilingual-MiniLM-L12-v2"
REV = "2c4055b12046f11709e9df2c122e59ffbdc2f900"
FILES = {
    "onnx/model_quantized.onnx": "66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc",
    "tokenizer.json": "b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441",
}
_lock = Lock()
_session = None
_inference = BoundedSemaphore(2)


def check(path, digest):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("Invalid encoder checksum")


def install():
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        path = ROOT / Path(name).name
        if not path.exists():
            tmp = path.with_suffix(".download")
            with urlopen(f"https://huggingface.co/{MODEL}/resolve/{REV}/{name}", timeout=120) as r:
                with tmp.open("wb") as out:
                    while chunk := r.read(1024 * 1024):
                        out.write(chunk)
            check(tmp, digest)
            tmp.replace(path)
        check(path, digest)


def _load():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    for name, digest in FILES.items():
        check(ROOT / Path(name).name, digest)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    engine = ort.InferenceSession(
        str(ROOT / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"]
    )
    # Build the session first so the tokenizer can reuse temporary model-loading allocations.
    tokenizer = Tokenizer.from_file(str(ROOT / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=128)
    return tokenizer, engine


def embed_batch(texts):
    import numpy as np

    global _session
    if _session is None:
        with _lock:
            if _session is None:
                _session = _load()
    tokenizer, engine = _session
    with _inference:
        encoded = [tokenizer.encode(text) for text in texts]
        length = max(len(e.ids) for e in encoded)
        fields = {
            "input_ids": "ids",
            "attention_mask": "attention_mask",
            "token_type_ids": "type_ids",
        }
        feed = {}
        for item in engine.get_inputs():
            pad = 1 if item.name == "input_ids" else 0
            feed[item.name] = np.asarray(
                [getattr(e, fields[item.name]) + [pad] * (length - len(e.ids)) for e in encoded],
                dtype=np.int64,
            )
        hidden = engine.run(None, feed)[0]
        mask = feed["attention_mask"][:, :, None]
        vectors = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
        return (vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)).astype(
            "<f4"
        )


def embed(text, *, catalogue=False):
    return embed_batch([text])[0]


if __name__ == "__main__":
    install()
