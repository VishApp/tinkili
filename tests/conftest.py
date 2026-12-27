"""No test may reach a paid provider or payment gateway unless it replaces the transport itself."""

import httpx
import pytest


def _blocked(*args, **kwargs):
    raise AssertionError(f"Unmocked network call in tests: {args[:2]}")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    for name in ("post", "get", "request"):
        monkeypatch.setattr(httpx, name, _blocked)
