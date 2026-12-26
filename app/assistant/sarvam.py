"""Sarvam API transport, usage accounting, speech recognition and translation."""

import math
import re
import struct
import unicodedata
from collections.abc import Callable

import httpx

from app.platform import activity, usage

Charge = Callable[[int], None]
DIRECT = frozenset("bn en gu hi kn ml mr od pa ta te".split())
LANGUAGES = DIRECT | frozenset("as brx doi kok ks mai mni ne sa sat sd ur".split())
_OFFLINE = "Sarvam is unavailable. Try typing a short command or use the shop controls."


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


def post(path: str, key: str, charge: Charge, paise: int, **kwargs) -> dict:
    if not key:
        raise ValueError(_OFFLINE)
    with usage.measure(path, kwargs) as meter:
        charge(paise)
        activity.provider(paise)
        try:
            response = httpx.post(
                "https://api.sarvam.ai/" + path,
                headers={"api-subscription-key": key},
                timeout=20,
                **kwargs,
            )
            response.raise_for_status()
            data = response.json()
            if isinstance(data, dict):
                meter.success(data)
                return data
        except (httpx.HTTPError, ValueError, UnicodeError):
            pass
        raise ValueError(_OFFLINE)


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
        raise ValueError(_OFFLINE)
    for marker, value in protected.items():
        if result.count(marker) != 1:
            raise ValueError("Check the original amount or code.")
        result = result.replace(marker, value)
    if numbers(text) != numbers(result):
        raise ValueError(
            "Numbers changed in translation. Please re-enter the details using digits."
        )
    return result.strip()
