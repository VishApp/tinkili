"""Sarvam API transport, usage accounting, speech recognition and translation."""

import math
import random
import re
import struct
import threading
import time
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from app.platform import activity, usage

Charge = Callable[[int], None]
DIRECT = frozenset("bn en gu hi kn ml mr od pa ta te".split())
LANGUAGES = DIRECT | frozenset("as brx doi kok ks mai mni ne sa sat sd ur".split())
_OFFLINE = "Sarvam is unavailable. Try typing a short command or use the shop controls."


class Unresolved(ValueError):
    """Nothing in the request was understood, so the conversation keeps its subject."""


def language_code(lang: str) -> str:
    code = lang.lower().replace("_", "-").split("-")[0]
    code = {"or": "od", "hinglish": "hi"}.get(code, code)
    if code not in LANGUAGES:
        raise ValueError("Choose a supported language.")
    return code + "-IN"


_SCRIPTS = {
    "ml": "MALAYALAM",
    "hi": "DEVANAGARI",
    "mr": "DEVANAGARI",
    "gu": "GUJARATI",
    "bn": "BENGALI",
    "ta": "TAMIL",
    "te": "TELUGU",
    "kn": "KANNADA",
    "pa": "GURMUKHI",
    "od": "ORIYA",
}


def matches_script(text, lang):
    script = _SCRIPTS.get(language_code(lang).split("-")[0])
    return not script or any(
        c.isalpha() and unicodedata.name(c, "").startswith(script) for c in text
    )


_BUSY = "Sarvam is busy. Please try again in a moment."
_TRANSIENT = {429, 502, 503, 504}
_breakers = {}
_breaker_lock = threading.Lock()


def _backoff(response):
    delay = random.uniform(0.2, 0.6)
    header = response.headers.get("Retry-After")
    if not header:
        return delay
    try:
        seconds = float(header)
    except ValueError:
        try:
            seconds = (parsedate_to_datetime(header) - datetime.now(UTC)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return delay
    return max(delay, seconds) if math.isfinite(seconds) else delay


def _circuit(path, delay):
    with _breaker_lock:
        failures, _ = _breakers.get(path, (0, 0))
        failures += 1
        wait = min(delay, 120) if delay > 2 else 0
        if failures >= 4:
            wait = max(wait, 5)
        _breakers[path] = (failures, time.monotonic() + wait)


def post(path: str, key: str, charge: Charge, paise: int, **kwargs) -> dict:
    if not key:
        raise Unresolved(_OFFLINE)
    for attempt in (1, 2):
        with _breaker_lock:
            if time.monotonic() < _breakers.get(path, (0, 0))[1]:
                raise Unresolved(_BUSY)
        with usage.measure(path, kwargs) as meter:
            charge(paise)
            activity.provider(paise)
            meter.outcome["attempt"] = attempt
            try:
                response = httpx.post(
                    "https://api.sarvam.ai/" + path,
                    headers={"api-subscription-key": key},
                    timeout=20,
                    **kwargs,
                )
                meter.outcome["httpStatus"] = response.status_code
                if response.status_code in _TRANSIENT:
                    delay = _backoff(response)
                    meter.outcome["reason"] = "throttled" if response.status_code == 429 else "busy"
                    _circuit(path, delay)
                else:
                    response.raise_for_status()
                    data = response.json()
                    if not isinstance(data, dict):
                        raise ValueError
                    with _breaker_lock:
                        _breakers.pop(path, None)
                    meter.success(data)
                    return data
            except httpx.TimeoutException:
                meter.outcome["reason"] = "timeout"
                _circuit(path, 0)
                raise Unresolved(_OFFLINE) from None
            except (httpx.HTTPError, ValueError) as exc:
                meter.outcome["reason"] = "http" if isinstance(exc, httpx.HTTPError) else "invalid_response"
                raise Unresolved(_OFFLINE) from None
        if attempt == 2 or delay > 2:
            break
        time.sleep(delay)
    raise Unresolved(_BUSY)


def validate_wav(audio: bytes) -> tuple[bytes, int]:
    error = "Record up to 30 seconds of 16 kHz mono 16-bit PCM WAV audio."
    if not 44 < len(audio) <= 1_000_000 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise ValueError(error)
    if struct.unpack_from("<I", audio, 4)[0] != len(audio) - 8:
        raise ValueError(error)
    fmt = struct.pack("<HHIIHH", 1, 1, 16000, 32000, 2, 16)
    pos, valid_format, pcm = 12, False, None
    while pos + 8 <= len(audio):
        tag, size = struct.unpack_from("<4sI", audio, pos)
        pos += 8
        if pos + size > len(audio):
            raise ValueError(error)
        if tag == b"fmt ":
            if valid_format or size < 16 or audio[pos : pos + 16] != fmt:
                raise ValueError(error)
            valid_format = True
        if tag == b"data":
            if not valid_format or pcm is not None or not 0 < size <= 960_000 or size % 2:
                raise ValueError(error)
            pcm = audio[pos : pos + size]
        pos += size + (size % 2)
    if pcm is None or pos != len(audio):
        raise ValueError(error)
    # Send only the validated PCM. Ancillary RIFF chunks can contain private metadata.
    header = struct.pack(
        "<4sI8sI16s4sI", b"RIFF", 36 + len(pcm), b"WAVEfmt ", 16, fmt, b"data", len(pcm)
    )
    return header + pcm, math.ceil(len(pcm) / 32000)


def recognize(audio: bytes, lang: str, key: str, charge: Charge) -> tuple[str, str | None]:
    clip, seconds = validate_wav(audio)
    requested = "unknown" if lang.lower() == "auto" else language_code(lang)
    data = post(
        "speech-to-text",
        key,
        charge,
        math.ceil(seconds * 49 / 60),
        files={"file": ("clip.wav", clip, "audio/wav")},
        data={"model": "saaras:v4", "mode": "transcribe", "language_code": requested},
    )
    transcript = data.get("transcript")
    if not isinstance(transcript, str) or not transcript.strip():
        raise ValueError("No clear speech. Try again or type the command.")
    detected = data.get("language_code")
    code = None if requested == "unknown" else requested
    if isinstance(detected, str) and detected:
        try:
            code = language_code(detected)
        except ValueError:
            pass
    return transcript.strip(), code


def transcribe(audio: bytes, lang: str, key: str, charge: Charge) -> str:
    text, _ = recognize(audio, lang, key, charge)
    return text


def digits(text: str) -> str:
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)


def numbers(text: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", digits(text))


def translate(text: str, source: str, target: str, key: str, charge: Charge) -> str:
    src, dst = language_code(source), language_code(target)
    if src == dst or not text.strip():
        return text
    protected = {}

    def mask(match):
        marker = f"[[{1001 + len(protected)}]]"
        if marker in text:
            raise ValueError("Please re-enter the numbers without brackets.")
        protected[marker] = match[0]
        return marker

    masked = re.sub(
        r"(?:₹|\bRs\.?|\bINR) *\d+(?:,\d+)*(?:\.\d+)?|\b[A-Z]+-?\d+\b|\b\d{8,}\b", mask, text
    )
    if max(len(text), len(masked)) > 2000:
        raise ValueError("Translate a shorter message.")
    data = post(
        "translate",
        key,
        charge,
        math.ceil(len(masked) / 5),
        json={
            "model": "sarvam-translate:v1",
            "input": masked,
            "source_language_code": src,
            "target_language_code": dst,
            "numerals_format": "international",
        },
    )
    result = data.get("translated_text")
    if not isinstance(result, str) or not result.strip() or len(result) > 4000:
        raise Unresolved(_OFFLINE)
    for marker, value in protected.items():
        if result.count(marker) != 1:
            raise ValueError("Check the original amount or code.")
        result = result.replace(marker, value)
    if numbers(text) != numbers(result):
        raise ValueError(
            "Numbers changed in translation. Please re-enter the details using digits."
        )
    return result.strip()
