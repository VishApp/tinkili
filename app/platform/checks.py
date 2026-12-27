"""Which check asked the merchant to clarify, and the shape the model proposed. Never what was said."""

import re
import sys
from contextvars import ContextVar

SITE = ContextVar("tinkili_check", default=None)


def site(frame):
    module = frame.f_globals["__name__"].rsplit(".", 1)[-1]
    return f"{module}.{frame.f_code.co_name}:{frame.f_lineno}"


def record(name):
    if (box := SITE.get()) is not None and re.fullmatch(r"[a-z_]+\.[a-z_0-9]+:\d+", name):
        box["check"] = name


def proposal(raw):
    """Keep the proposed kind and which fields were filled, so rejected shapes can be counted."""
    if (box := SITE.get()) is not None and re.fullmatch(r"[a-z_]+", str(raw.get("type"))):
        fields = sorted(k for k in raw if k != "type" and re.fullmatch(r"[A-Za-z_]+", k))
        box["proposal"] = {"type": raw["type"], "fields": fields}


def clarification(message=None):
    record(site(sys._getframe(1)))
    return {"type": "clarify"} if message is None else {"type": "clarify", "message": message}
