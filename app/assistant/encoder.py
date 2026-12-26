"""Pinned multilingual sentence encoder. Download only during installation, never on a turn."""

import hashlib
import os
from pathlib import Path
from threading import Lock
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
_cache = {}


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
    tokenizer = Tokenizer.from_file(str(ROOT / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=128)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    engine = ort.InferenceSession(
        str(ROOT / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"]
    )
    return tokenizer, engine


def embed(text, *, catalogue=False):
    import numpy as np

    global _session
    with _lock:
        fingerprint = hashlib.sha256(text.encode()).digest()
        if catalogue and fingerprint in _cache:
            return _cache[fingerprint]
        if _session is None:
            _session = _load()
        tokenizer, engine = _session
        encoded = tokenizer.encode(text)
        fields = dict(
            input_ids=encoded.ids,
            attention_mask=encoded.attention_mask,
            token_type_ids=encoded.type_ids,
        )
        feed = {i.name: np.asarray([fields[i.name]], dtype=np.int64) for i in engine.get_inputs()}
        hidden = engine.run(None, feed)[0][0]
        vector = np.average(hidden, axis=0, weights=encoded.attention_mask)
        result = (vector / max(np.linalg.norm(vector), 1e-9)).astype("<f4")
        if catalogue:
            if len(_cache) >= 2048:
                _cache.pop(next(iter(_cache)))
            _cache[fingerprint] = result
        return result


if __name__ == "__main__":
    install()
