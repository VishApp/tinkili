"""Select owner reports for customer orders without intercepting restock commands."""

import re

from app.platform import checks
from app.reports.periods import period_for

from .metrics import EVENTS

QUEUE = {
    "order_queue": None,
    "order_to_pack": "paid",
    "order_packing": "packing",
    "order_ready": "ready",
}
TOPICS = {*EVENTS, *QUEUE, "order_delivery"}
GUIDE = "Ask for all orders received, packed or picked up, or open Orders to check one order."
_ORDER = r"\borders?\b|ऑर्डर|आर्डर|ഓർഡ|ഓഡർ"
_RESTOCK = (
    r"\b(?:re[ -]?order|restock|should (?:i|we) order|need to order|order more|purchase order|supplier)\b"
    r"|ഓർഡർ ചെയ്യണം|ऑर्डर करूँ"
)
_YESTERDAY = r"\b(?:yesterday|innale)\b|ഇന്നലെ"
_WHEN = r"\b(?:today|todays|week|month|days|aaj|innu)\b|ഇന്ന്|ഇന്നത്തെ|ആഴ്ച|മാസ|आज|हफ्त|महीन"
_FOLLOW = (
    r"(?:(?:and|what about|how about|then) )?(?:how many (?:of them )?)?"
    r"(?:(?:were|are|got|have been|did we) )?"
    r"(?:packed|picked[ -]?up|collected|handed over|completed|delivered|ready(?: for pickup)?|"
    r"still pending|pending|being packed|yesterday|ഇന്നലെ|innale)"
    r"(?: today| yesterday| now| (?:in |for )?(?:the )?(?:last )?(?:7 days|30 days|week|month))?"
)
_COUNT_WORDS = frozenset(
    """
    a all and any are at awaiting be been being can collected collection complete completed could
    count customer customers day days delivered deliveries delivery did do does for get give got hand
    handed has have how i in incoming is last many me month my need new now number of on open order
    orders our out over pack packed packing past pending pick picked pickup place placed please
    ready receive received report s shop show so far status still store summary tell the them there
    these this to today todays total up us waiting was we week were what yesterday yet you
    innu innathe innale ethra aaj kitne hue huye ki ka ke liye hain hai kiye
""".split()
)


def _unsupported(text):
    remaining = re.sub(r"\b(?:7|30) (?:days\b|दिन|ദിവസ)", "", text)
    if re.search(
        r"[#₹]|\d|^(?:please )?(?:pack|complete|deliver) |\b(?:my|this|that) order\b", remaining
    ):
        return True
    return bool(set(re.findall("[a-z]+", remaining)) - _COUNT_WORDS)


def _topic(text):
    if re.search(r"\b(?:delivered|deliveries|delivery)\b|डिलीवर|डिलिवर|ഡെലിവ|ഡിലിവ", text):
        return "order_delivery"
    if re.search(
        r"\b(?:to pack|to be packed|need packing|waiting for packing)\b|पैक करने|പാക്ക് ചെയ്യാന", text
    ):
        return "order_to_pack"
    if re.search(r"\b(?:packing|being packed)\b|പാക്ക് ചെയ്യുന്നു", text):
        return "order_packing"
    if re.search(
        r"\b(?:are ready|ready now|ready for (?:pick[ -]?up|collection)|"
        r"(?:yet to be|awaiting|waiting to be) (?:picked up|collected)|awaiting pickup)\b"
        r"|तैयार हैं|पिकअप के लिए तैयार|റെഡിയാ|കൈമാറാന",
        text,
    ):
        return "order_ready"
    if re.search(
        r"\b(?:pending|open|waiting|in progress|awaiting|status)\b|बाकी|पेंडिंग|ബാക്കി|പെൻഡിംഗ്", text
    ):
        return "order_queue"
    if re.search(r"\b(?:packed|pack|ready)\b|पैक|तैयार|പാക്ക്|പായ്ക്ക്|പാക്കു|റെഡി", text):
        return "order_packed"
    if re.search(
        r"\b(?:collect(?:ed)?|picked[ -]?up|completed|handed over)\b|ले गए|पिकअप|പിക്കപ്പ്|എടുത്തു പോയ|കൊണ്ടുപോയ|കൈമാറി",
        text,
    ):
        return "order_collected"
    if re.search(
        r"\b(?:orders|placed|received|new|incoming|total|count)\b|कितन|आए|എത്ര|വന്ന|ലഭിച്ച", text
    ):
        return "order_placed"
    return None


def select(text, prior=None):
    if re.fullmatch(r"what(?:'s| is) ready (?:now|for pickup(?: now)?)", text):
        return {"type": "query", "topic": "order_ready", "period": "day"}
    follow = prior and prior.kind in TOPICS and re.fullmatch(_FOLLOW, text)
    if not follow and (not re.search(_ORDER, text) or re.search(_RESTOCK, text)):
        return None
    if _unsupported(text):
        return checks.clarification(GUIDE)
    topic = _topic(text) or (prior.kind if follow else None)
    if not topic:
        return checks.clarification(GUIDE)
    yesterday = re.search(_YESTERDAY, text)
    period = period_for(re.sub(_YESTERDAY, "", text))
    if (
        not period
        or (yesterday and re.search(_WHEN, text))
        or re.search(r"\b(?:years?|weeks|months|earlier|ago|tomorrow|hours?)\b|कल|നാളെ", text)
    ):
        return {
            "type": "clarify",
            "message": "Choose today, yesterday, the last 7 or the last 30 days.",
        }
    if yesterday:
        period = "yesterday"
    elif follow and topic not in QUEUE and not re.search(_WHEN, text):
        period = prior.period
    return {"type": "query", "topic": topic, "period": period}
