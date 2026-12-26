"""Only a positive grocery list may enter the shared counter interpreter."""

import re
import unicodedata

from app.assistant import language
from app.shop.locations import STORES

_NOT_A_LIST = re.compile(
    r"[?？؟₹]|(?:^|[\s,])[-−]\s*\d|\d[/:\-]\d|"
    r"\b(?:no|not|never|without|don't|dont|instead|except|maybe|either|or|nahi|mat|"
    r"cancel|remove|delete|change|replace|edit|undo|set|confirm|checkout|place|"
    r"order(?:s|ed)?|deliver\w*|pickup|paid|pay|cash|upi|credit|refund|due|"
    r"bill|sold|sell|sales?|bought|gave|received|restock|stock|profit|revenue|"
    r"prices?|costs?|available|availability|find|compare|check|nearby|"
    r"today|yesterday|tomorrow|last|days?|weeks?|months?|aaj|kal|"
    r"do (?:i|we|you|they)|shops?|stores?)\b|"
    r"വേണ്ട|അല്ല|ഒഴിവാ|ഇല്ല|വില|ലഭ്യമാണോ|നാളെ|ഇന്നലെ|"
    r"नहीं|नही|हटाओ|मत |दाम|कीमत|मिलेगा|वापस|வேண்டாம்|விலை|கிடைக்குமா|"
    r"ಬೇಡ|ಬೆಲೆ|ಇದೆಯಾ|দাম|আছে কি|ధర|ఉందా|મળશે|ભાવ|قیمت",
)
_PREFIX = re.compile(
    r"^(?:please |pls |kindly )?(?:i need|i want|i would like|i'd like|give me|"
    r"(?:can|could) i (?:get|have|order)|(?:can|could|would) you (?:please )?add|"
    r"(?:order|buy)(?= (?:\d|one |two |three |four |five |six |seven |eight |nine |ten ))|"
    r"add to (?:my |the )?(?:basket|cart)|add|mujhe|mujhko|मुझे|मुझको|എനിക്ക്) "
)
_SUFFIX = re.compile(
    r"(?: (?:to (?:my |the )?(?:cart|basket)|please|pls|de do|dijiye|chahiye|"
    r"चाहिए|दीजिए|दे दो|വേണം|തരൂ|തരാമോ))+$"
)
_LABELS = {
    "पैकेट": "packet",
    "പാക്കറ്റ്": "packet",
    "പാക്കറ്റുകൾ": "packets",
    "പാലും": "പാൽ",
    "ബ്രെഡും": "ബ്രെഡ്",
    "ബ്രഡും": "ബ്രെഡ്",
    "മുട്ടയും": "മുട്ട",
    "അരിയും": "അരി",
    "ചായയും": "ചായ",
    "ബ്രഡ്": "ബ്രെഡ്",
    "കിലോ": "kg",
    "किलो": "kg",
    "और": "and",
    "ഒപ്പം": "and",
}
_WORD = re.compile(r"(?<!\S)(" + "|".join(_LABELS) + r")(?=[ ,]|$)")


def shopping_text(raw: str, products: list[dict]) -> str:
    text = unicodedata.normalize("NFC", raw).lower().replace("’", "'")
    text = " ".join(text.strip(" .!।").split())
    if re.match(r"^(?:please )?(?:can|could|would) ", text) or text.endswith("തരാമോ?"):
        text = text.removesuffix("?")
    text = _SUFFIX.sub("", _PREFIX.sub("", text))
    if (
        not text
        or _NOT_A_LIST.search(text)
        or language.is_question(text)
        or any(name.lower() in text for name in STORES.values())
    ):
        return ""
    text = _WORD.sub(lambda m: _LABELS[m[0]], text)
    text = re.sub(r"^(?:a|an) ", "1 ", text)
    text = re.sub(r" (?:with|plus) (?=\d)", " and ", text)
    normalized = language.normalize(text)
    if not re.search(r"(?<!\w)\d+(?:kg|l)?(?!\w)", normalized):
        if normalized.isascii() or re.search(r"\d", normalized):
            return ""
        if normalized in language.Catalog(products, []).names:
            return ""
    return text
