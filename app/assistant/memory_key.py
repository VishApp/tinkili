"""Phrase identities must survive provider rotation without using a provider credential."""

import os
import secrets
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

_EPHEMERAL = secrets.token_hex(32)


@lru_cache(maxsize=8)
def _local_secret(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = directory / "memory.key"
    if not target.exists():
        with NamedTemporaryFile(dir=directory) as tmp:
            tmp.write(secrets.token_hex(32).encode())
            tmp.flush()
            try:
                os.link(tmp.name, target)
            except FileExistsError:
                pass
    if target.is_symlink() or target.stat().st_mode & 0o077:
        raise RuntimeError("The local memory key must be private.")
    value = target.read_text().strip()
    if len(value) < 32:
        raise RuntimeError("Invalid local memory key.")
    return value


def signing_key(provider_key=None):
    configured = os.environ.get("TINKILI_MEMORY_KEY", "")
    if configured:
        if len(configured) < 32 or configured == provider_key:
            raise RuntimeError(
                "Configure an independent Tinkili memory key of at least 32 characters."
            )
        return configured
    if os.getenv("K_SERVICE") or os.getenv("TINKILI_MODE") == "cloud":
        # Without a shared secret a cold start forgets old matches. Never reuse Sarvam credentials.
        return _EPHEMERAL
    return _local_secret(Path.home() / ".cache" / "tinkili")
