"""Which code path asked the merchant to clarify. Never what was said."""

import re
import sys
from contextvars import ContextVar

SITE = ContextVar("tinkili_check", default=None)


def site(frame):
    return frame.f_globals["__name__"].rsplit(".", 1)[-1] + "." + frame.f_code.co_name


def record(name):
    if (box := SITE.get()) is not None and re.fullmatch(r"[a-z_]+\.[a-z_0-9]+", name):
        box["check"] = name


def clarification(message=None):
    record(site(sys._getframe(1)))
    return {"type": "clarify"} if message is None else {"type": "clarify", "message": message}
