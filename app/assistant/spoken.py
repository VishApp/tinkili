"""Short playback of server-produced answers and counter reviews."""

import base64
import hmac
import json
import math
import os
import re
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.assistant import sarvam
from app.platform import activity, auth
from app.reports.item_sales import spoken_units

router = APIRouter()
_LIMIT = 320
_UNAVAILABLE = "Audio is unavailable. You can still read the details here."


class Speech(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    text: str = Field(min_length=1, max_length=_LIMIT)
    lang: str = Field(pattern="^[a-z]{2}-IN$")
    expires: int = Field(gt=0)
    signature: str = Field(pattern="^[0-9a-f]{64}$")


def _sign(user, key, text, lang, expires):
    payload = json.dumps([user.uid, user.shop_id, text, lang, expires]).encode()
    signing_key = hmac.digest(key.encode(), b"tinkili:spoken:v1", "sha256")
    return hmac.digest(signing_key, payload, "sha256").hex()


def _readable(plan):
    if plan.get("readout"):
        return [plan["readout"]]
    if plan["kind"] == "guide":
        return plan["lines"]
    if plan.get("tab") == "credit":
        return []
    if plan["kind"] == "answer":
        return [plan["title"], *plan["lines"]]
    if plan["kind"] != "review":
        return []
    action = plan["action"]["type"]
    if action in {"buy", "watch", "shared"}:
        return [plan["title"], *plan["lines"]]
    if action == "receive":
        return [plan["title"], plan["lines"][0]]
    if action not in {"sale", "pickup"}:
        return []
    # Stop before customer names, account histories and free-form details.
    source = plan["original"].splitlines()[1:] if "original" in plan else plan["lines"]
    rows = [plan["title"]]
    paid = False
    for raw, line in zip(source, plan["lines"]):
        if re.fullmatch(r"Credit · ₹[\d,.]+", raw):
            rows.append(line)
            break
        if paid:
            break
        if re.fullmatch(r"\d+ × .+ · ₹[\d,.]+ · \d+ left", raw):
            rows.append(line)
        elif re.fullmatch(r"(Cash|UPI) · ₹[\d,.]+", raw):
            rows.append(line)
            if "paid" not in plan["action"]:
                break
            paid = True
    return rows


def _say(line, code):
    line = line if line.endswith((".", "?", "!", "।")) else line + "."
    return (
        line.replace(" · ", ", ")
        .replace(" × ", " ")
        .replace(" → ", " to " if code == "en-IN" else ", ")
    )


def offer(plan, lang, user, key):
    private_prompt = (
        plan["kind"] == "clarify" and plan.get("tab") == "credit"
        and plan.get("privateSummary") and plan.get("readout")
    )
    if not key or user.role == "shopper" or (
        plan["kind"] not in {"answer", "review", "guide"} and not private_prompt
    ):
        return plan
    code = sarvam.language_code(lang)
    if code.split("-")[0] not in sarvam.DIRECT:
        return plan
    if code != "en-IN" and "original" not in plan:
        return plan
    rows = _readable(plan)
    if not rows:
        return plan
    if code == "en-IN" and plan.get("insight", {}).get("kind") == "units":
        text = _say(spoken_units(plan["insight"]), code)
    else:
        # Speak every line that fits. A reply too long to read aloud keeps its first lines
        # and, in English, says the rest is on screen.
        sentences = [_say(line, code) for line in rows]
        more = " The rest is on screen." if code == "en-IN" else ""
        text = " ".join(sentences)
        while len(sentences) > 2 and len(text) > _LIMIT:
            sentences.pop()
            text = " ".join(sentences) + more
    if not sarvam.matches_script(text, code):
        return plan
    if len(text) > _LIMIT:
        return plan
    expires = int(time.time()) + 600
    return {
        **plan,
        "speech": dict(
            text=text,
            lang=code,
            expires=expires,
            signature=_sign(user, key, text, code, expires),
        ),
    }


def _render(text, lang, key, charge):
    data = sarvam.post(
        "text-to-speech",
        key,
        charge,
        math.ceil(len(text) / 5),
        json={
            "text": text,
            "language_code": lang,
            "model": "bulbul:v4-flash",
            "speaker": "aparna_en_companion",
            "speech_sample_rate": 16000,
            "enable_preprocessing": True,
            "output_audio_codec": "wav",
        },
    )
    clips = data.get("audios")
    if not isinstance(clips, list) or len(clips) != 1 or not isinstance(clips[0], str):
        raise ValueError(_UNAVAILABLE)
    if len(clips[0]) > 1_340_000:
        raise ValueError(_UNAVAILABLE)
    wav, _ = sarvam.validate_wav(base64.b64decode(clips[0], validate=True))
    return base64.b64encode(wav).decode()


@router.post("/api/listen")
def listen(
    ticket: Speech, request: Request, user: Annotated[auth.Principal, Depends(auth.identify)]
):
    if user.role == "shopper":
        raise HTTPException(403, "Only the shopkeeper can play this answer.")
    request.app.state.db.check_active(user.shop_id)
    activity.language(ticket.lang)
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        raise HTTPException(503, _UNAVAILABLE)
    expected = _sign(user, key, ticket.text, ticket.lang, ticket.expires)
    if not hmac.compare_digest(ticket.signature, expected) or ticket.expires <= time.time():
        raise HTTPException(403, "Open a new answer or review to listen.")
    try:
        audio = _render(
            ticket.text,
            ticket.lang,
            key,
            lambda cost: request.app.state.db.charge(user.uid, user.ip, cost),
        )
    except ValueError:
        raise HTTPException(503, _UNAVAILABLE) from None
    return {"audio": audio}
