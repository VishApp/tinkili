"""Collect a new item's details. Only the existing review/confirmation path may save it."""

import re
from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.assistant import language, sarvam
from app.shop import domain, transactions


class Guide(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    name: str | None = Field(None, min_length=1, max_length=90)
    price: int | float | None = Field(None, gt=0, le=10_000_000)
    qty: int | float | None = Field(None, ge=0, le=1_000_000)
    unit: str | None = Field(None, min_length=1, max_length=24)
    cost: int | float | None = Field(None, ge=0, le=10_000_000)
    expiry: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("name", "unit")
    @classmethod
    def label(cls, value):
        if value is None:
            return None
        value = domain.clean(value)
        if not any(c.isalpha() for c in value):
            raise ValueError("Use a name or unit.")
        return value

    @field_validator("price", "cost")
    @classmethod
    def money(cls, value):
        if value is not None:
            domain.money(value, zero=True)
        return value

    @model_validator(mode="after")
    def quantity_matches_unit(self):
        if self.qty is not None:
            self.qty = domain.quantity(self.qty, self.unit or "piece", True)
        return self

    @field_validator("expiry")
    @classmethod
    def valid_date(cls, value):
        if value is not None:
            date.fromisoformat(value)
        return value


_REQUIRED = ("name", "price", "qty", "unit")
_PROMPTS = {
    "en": {
        "title": "Add a new item",
        "name": "What’s the item called? Include the pack size if it matters.",
        "price": "What’s the selling price for one?",
        "qty": "How many do you have? You can say “12 packets”.",
        "unit": "What do you sell it by? For example, a piece, packet or bottle.",
        "duplicate": "That item is already in Stock. What’s the new item’s exact name or pack size?",
        "retry": "I couldn’t tell for sure.",
        "cancel": "Cancelled",
        "unchanged": "No item was added.",
    },
    "ml": {
        "title": "പുതിയ സാധനം ചേർക്കാം",
        "name": "സാധനത്തിന്റെ പേര് എന്താണ്? ആവശ്യമെങ്കിൽ പാക്കിന്റെ അളവും പറയൂ.",
        "price": "ഒന്നിന്റെ വിൽപ്പന വില എത്രയാണ്?",
        "qty": "എത്ര എണ്ണം സ്റ്റോക്കിലുണ്ട്? ഉദാഹരണത്തിന്, പന്ത്രണ്ട് പാക്കറ്റ്.",
        "unit": "എന്ത് അളവിലാണ് വിൽക്കുന്നത്? ഉദാഹരണത്തിന്, എണ്ണം, പാക്കറ്റ് അല്ലെങ്കിൽ കുപ്പി.",
        "duplicate": "ഈ സാധനം സ്റ്റോക്കിലുണ്ട്. പുതിയതിന്റെ കൃത്യമായ പേരോ പാക്കിന്റെ അളവോ പറയാമോ?",
        "retry": "വ്യക്തമായില്ല.",
        "cancel": "റദ്ദാക്കി",
        "unchanged": "സാധനം ചേർത്തിട്ടില്ല.",
    },
    "hi": {
        "title": "नया सामान जोड़ें",
        "name": "सामान का नाम क्या है? ज़रूरत हो तो पैक का साइज़ भी बताइए।",
        "price": "एक का बिक्री मूल्य कितना है?",
        "qty": "कितने हैं? जैसे, बारह पैकेट।",
        "unit": "किस इकाई में बेचते हैं? जैसे, पीस, पैकेट या बोतल।",
        "duplicate": "यह सामान पहले से स्टॉक में है। नए सामान का सही नाम या पैक का साइज़ बताइए।",
        "retry": "साफ़ समझ नहीं आया।",
        "cancel": "रद्द किया",
        "unchanged": "कोई सामान नहीं जोड़ा गया।",
    },
}


def _reply(state, lang, issue=None):
    field = next((key for key in _REQUIRED if key not in state), "name")
    cancelled = issue == "cancel"

    def words(code):
        copy = _PROMPTS[code]
        if cancelled:
            return copy["cancel"], copy["unchanged"]
        prompt = copy["duplicate"] if issue == "duplicate" else copy[field]
        if issue == "retry":
            prompt = copy["retry"] + " " + prompt
        title = copy["title"]
        if state.get("name") and field != "name":
            prompt = state["name"] + " · " + prompt
        return title, prompt

    code = sarvam.language_code(lang).split("-")[0]
    title, prompt = words(code if code in _PROMPTS else "en")
    reply = dict(kind="answer" if cancelled else "guide", title=title, lines=[prompt], tab="stock")
    if cancelled:
        reply["cancelled"] = True
    else:
        reply.update(guide=state, field=field)
    if code in ("hi", "ml"):
        reply["original"] = "\n".join(words("en"))
    return reply


_NEW = (
    r"(?:new|naya|nayi|naye|puthiya|puthiyoru|പുതിയ(?:ൊരു)?|नया|नई|नए)\s*"
    r"(?:items?|products?|pack|sku|samaan|saman|saadhanam|saadanam|"
    r"സാധന(?:ം|ങ്ങൾ)|ഉൽപ്പന്നം|ഉത്പന്നം|ഐറ്റം|ഐട്ടം|പ്രോഡക്ട്|सामान|आइटम|प्रोडक्ट|उत्पाद|चीज़?)"
)
_START = re.compile(rf"(?:{_NEW}|(?:add|register|create) (?:an? )?(?:item|product)\b)", re.I)
_ADD = re.compile(
    r"\b(?:add|create|register|list|received|got|came|arrived|bought|stocked|aaya|aya|aayi|vannu|cherkkan)\b|"
    r"ചേർ|ചേര്|വന്നു|വന്നി|എത്തി|വാങ്ങി|ആഡ്|ആഡ്ഡ്|जोड़|जोड|डाल|आया|आई|आए|ऐड",
    re.I,
)
_CANCEL = re.compile(
    r"(?:please )?(?:cancel(?: that| this| it)?|stop(?: listening| now| the conversation)?|"
    r"end(?: (?:the )?(?:conversation|chat|session))?|never mind|nevermind|forget it|discard|"
    r"വേണ്ട|വേണ്ടാ|മതി(?:,? മതി)?|നിർത്താം|നിർത്തുക|നിർത്തൂ|റദ്ദാക്കൂ|റദ്ദാക്കുക|ക്യാൻസൽ|വിടൂ|venda|vendaa|"
    r"रद्द(?: कर दो| करें| करो)?|रहने दो|छोड़ दो|कैंसल|बंद कर दो|बंद करो|बस(?: करो)?|cancel karo)(?:,? please)?",
    re.I,
)


def _start(text):
    if re.match(r"^(?:please )?add [^\d,]", text, re.I) and re.search(
        r",\s*\d+\s+\w+[, ]+.*\b(?:sell at|selling price|price)\b", text, re.I
    ) and not _START.search(text):
        return re.sub(r"^(?:please )?add ", "", text, flags=re.I)
    match = _START.search(text)
    if not match:
        return None
    if re.search(
        r"\b(?:which|how many|should (?:we|i)|recommend|suggest|sold|sales|bill|basket|cart|shopping list)\b|ഏതൊക്കെ|कौन",
        text,
        re.I,
    ):
        return None
    if (
        not _ADD.search(text)
        and not re.search(r"\b(?:i|we) have (?:a |an )?new", text, re.I)
        and match.start() != 0
    ):
        return None
    rest = text[match.end() :].strip(" ,:.-")
    if name := re.search(r"(?:^|\s)(?:called|named|name is|പേര്|नाम है)\s+(.+)", rest, re.I):
        return name[1]
    if _ADD.search(rest) or re.match(
        r"(?:to |in |into |for |has |is here|can |please |my |help |shop|കട|എന്റെ|है|मेरी|मेरे)",
        rest,
        re.I,
    ):
        return ""
    return rest


_UNITS = {
    "piece": "piece pieces pc pcs unit units each എണ്ണം പീസ് नग पीस",
    "packet": "pack packs packet packets pkt pkts പാക്കറ്റ് പാക്കറ്റുകൾ പാക്കറ്റുകള്‍ പാക്ക് पैकेट पैक पैकेट्स",
    "bottle": "bottle bottles കുപ്പി കുപ്പികൾ ബോട്ടിൽ बोतल बोतलें",
    "box": "box boxes ബോക്സ് പെട്ടി डिब्बा डिब्बे बॉक्स",
    "kg": "kg kgs kilo kilos കിലോ കിലോഗ്രാം किलो किलोग्राम",
    "litre": "l litre litres liter liters ലിറ്റർ लीटर",
    "loaf": "loaf loaves",
    "dozen": "dozen ഡസൻ दर्जन",
    "bar": "bar bars",
    "bag": "bag bags",
    "jar": "jar jars",
    "tin": "tin tins can cans",
    "carton": "carton cartons",
    "tub": "tub tubs",
    "sachet": "sachet sachets",
    "pair": "pair pairs",
}
_UNIT = {alias: unit for unit, words in _UNITS.items() for alias in words.split()}
_PRICE = r"(?:(?:selling|sale|retail) )?(?:price|mrp)|sell(?:ing)? (?:at|for)|വിൽപ്പന വില|വില|പ്രൈസ്|कीमत|दाम|भाव|daam"
_COST = r"(?:(?:unit|purchase|buying) )?cost(?: price)?|(?:buying|purchase) price|bought (?:at|for)|വാങ്ങിയ വില|വാങ്ങിയ തുക|लागत|खरीद मूल्य"
_QTY = r"stock|quantity|qty|count|opening stock|i have|we have|there are|സ്റ്റോക്ക്|എണ്ണം|എന്റെ കയ്യിൽ|मेरे पास|स्टॉक|मात्रा"
_EXPIRY = r"expiry(?: date)?|expires?(?: on)?|എക്സ്പയറി|एक्सपायरी"
_LABELS = {
    "cost": _COST,
    "price": _PRICE,
    "qty": _QTY,
    "unit": "unit|per|യൂണിറ്റ്|इकाई",
    "expiry": _EXPIRY,
}
_MARKER = re.compile(rf"(?<!\S)(?:{_COST}|{_PRICE}|{_QTY}|{_EXPIRY})(?=\s|:)", re.I)


def _parts(raw):
    raw = re.sub(r"(?<=\d),(?=\d{3}\b)", "", raw)
    raw = re.sub(r"\s+(?:and|aur|और|പിന്നെ)\s+(?=₹|\d)", ", ", raw, flags=re.I)
    raw = re.sub(r"(?<!sell)(?<!selling)\s+at\s+(?=₹|rs\.?)", ", ", raw, flags=re.I)
    for part in re.split(r"\s*[,;]\s*", raw):
        start = 0
        for marker in _MARKER.finditer(part):
            prefix = part[start : marker.start()].strip()
            if not prefix or prefix.casefold() in {"the", "change", "change the", "and"}:
                continue
            yield re.sub(r"\s+(?:and|aur|और|പിന്നെ)$", "", prefix, flags=re.I)
            start = marker.start()
        yield part[start:].strip()


_CURRENCY = r"(?:₹|rs\.?|inr|rupees?|rupaye|രൂപ|രൂപയാണ്|രൂപയ്ക്ക്|रुपये|रुपया|रुपए)"
_NUMBERS = {
    "പതിനഞ്ച്": "15",
    "ഇരുപത്": "20",
    "ഇരുപത്തി അഞ്ച്": "25",
    "ഇരുപത്തഞ്ച്": "25",
    "മുപ്പത്": "30",
    "നാൽപ്പത്": "40",
    "അമ്പത്": "50",
    "അറുപത്": "60",
    "നൂറ്": "100",
    "പന്ത്രണ്ട്": "12",
    "പന്ത്രണ്ടു": "12",
    "പത്ത്": "10",
    "बीस": "20",
    "पचास": "50",
    "तीस": "30",
    "पंद्रह": "15",
    "पच्चीस": "25",
    "चालीस": "40",
    "सौ": "100",
    "bees": "20",
    "pachaas": "50",
    "pachas": "50",
    "pachis": "25",
    "tees": "30",
}


def _unit(text):
    text = re.sub(r"^(?:a |an |one |1 )", "", text)
    if text in _UNIT:
        return _UNIT[text]
    if re.fullmatch(r"[1-9]\d{0,4}(?:\.\d{1,2})?(?:ml|g|kg|l)", text):
        return text
    raise ValueError


def _numeric(raw):
    text = raw.casefold()
    for word, number in _NUMBERS.items():
        text = re.sub(rf"(?<!\S){word}(?!\S)", number, text)
    return language.normalize(text)


def _parse(raw, field):
    if raw.startswith("."):
        raise ValueError
    text = _numeric(raw)
    text = re.sub(r"^(?:and |aur |और |പിന്നെ |(?:no,? )?change (?:the )?|the )", "", text)
    key = None
    for label, pattern in _LABELS.items():
        match = re.fullmatch(rf"(?:{pattern})\s*(?::|=|\bis\b|\bto\b|ആണ്|है)?\s*(.+)", text)
        if match:
            key, text = label, match[1].strip()
            break
    if key == "expiry":
        return {"expiry": date.fromisoformat(text).isoformat()}
    text = re.sub(r"\s+(?:ആണ്|ഉണ്ട്|है|हैं|hai|hain|in stock|available|left|each|for 1)$", "", text)
    if key == "unit" or (key is None and field == "unit" and not re.search(_CURRENCY, text)):
        return {"unit": _unit(text)}
    if not key and text in _UNIT:
        return {"unit": _unit(text)}
    amount = re.fullmatch(
        rf"({_CURRENCY})?\s*(\d+(?:\.\d{{1,2}})?)\s*({_CURRENCY})?(?:\s+(?:per|a|for each|ഒരു|प्रति)\s+(.+))?",
        text,
    )
    if amount and (
        key in ("price", "cost")
        or amount[1]
        or amount[3]
        or amount[4]
        or (not key and field == "price")
    ):
        if key == "qty":
            raise ValueError
        fields = {key or "price": language.parse_amount(amount[2])}
        if amount[4]:
            fields["unit"] = _unit(amount[4])
        return fields
    count = re.fullmatch(r"(\d+(?:\.\d{1,3})?)\s*(.*)", text)
    if count and key in ("qty", None):
        result = {"qty": language.parse_amount(count[1])}
        if count[2]:
            result["unit"] = _unit(count[2])
        elif not key and field != "qty":
            raise ValueError
        return result
    raise ValueError


def _name(text, products):
    label = re.sub(
        r"^(?:(?:the |its |product |item )?name(?: is)?|it['’]s(?: called)?|it is(?: called)?|called|"
        r"(?:ഇതിന്റെ )?പേര്|(?:इसका )?नाम(?: है)?)\s*[:=]?\s+",
        "",
        text,
        flags=re.I,
    )
    label = re.sub(r"\s+(?:ആണ്|है|hai)$", "", label).strip(" .")
    if re.search(
        r"[,;₹?]|\b(?:and|or|sold|paid|sell|bill|cancel|confirm|yes|ok|proceed|save|price|cost|stock)\b|"
        r"\d+\s+\d+$|(?:^|\s)\d+$|वाला नहीं|അല്ലെങ്കിൽ|या फिर",
        label,
        re.I,
    ):
        raise ValueError
    label = domain.clean(label)
    catalog = language.Catalog(products, [])
    if domain.norm(label) in {domain.norm(p["id"]) for p in products} or catalog.names.get(
        language.normalize(label)
    ):
        raise LookupError
    return label


def turn(text, previous, products, lang):
    raw = " ".join(text.split()).rstrip(" .!?।")
    start = _start(raw)
    if start is None and previous is None:
        return None
    state = (
        Guide.model_validate(previous).model_dump(exclude_none=True)
        if previous is not None and start is None
        else {}
    )
    if start is None and _CANCEL.fullmatch(raw):
        return _reply({}, lang, "cancel")
    if start is None and (
        language.is_question(text)
        or raw.casefold() in {"stock", "inventory", "expiry", "today", "ഇന്നത്തെ സ്റ്റോക്ക്", "स्टॉक"}
        or re.search(
            r"\b(?:sales|profit|revenue|restock|undo|report|bills|credit|sold)\b|വിൽപ്പന(?! വില)|കച്ചവടം|ലാഭം|बिक्री|मुनाफा",
            raw,
            re.I,
        )
    ):
        return None
    if start == "":
        return _reply({}, lang)
    raw = start if start is not None else raw
    updates = {}
    try:
        parts = list(_parts(raw))
        if sum(bool(re.fullmatch(r"\d+(?:\.\d+)?", _numeric(part))) for part in parts) > 1:
            raise ValueError
        for part in parts:
            expected = next((k for k in _REQUIRED if k not in state and k not in updates), None)
            if not part or expected is None and not updates:
                raise ValueError
            numeric = re.fullmatch(r"(\d+)\s+(.+)", _numeric(part))
            detail = re.match(
                rf"(?:{_PRICE}|{_COST}|{_QTY}|{_EXPIRY}|{_CURRENCY})(?=\s|:|\d)", part, re.I
            )
            if (
                expected == "name"
                and not detail
                and not (numeric and (numeric[2] in _UNIT or re.fullmatch(_CURRENCY, numeric[2])))
            ):
                fields = {"name": _name(part, products)}
            else:
                fields = _parse(part, expected)
            if any(fields[key] != updates[key] for key in updates.keys() & fields.keys()):
                raise ValueError
            if "unit" in fields and "unit" in state and fields["unit"] != state["unit"]:
                raise ValueError
            updates.update(fields)
        result = Guide.model_validate({**state, **updates}).model_dump(exclude_none=True)
    except LookupError:
        return _reply(state, lang, "duplicate")
    except ValueError:
        return _reply(state, lang, "retry")
    if any(k not in result for k in _REQUIRED):
        return _reply(result, lang)
    action = {"type": "product", **result}
    transactions.validate(action)
    return action


def review(plan, lang):
    from app.reports.stock_language import format_amount

    code = sarvam.language_code(lang).split("-")[0]
    a = plan["action"]
    value = domain.rs(domain.money(a["price"]))
    qty = a["qty"]
    if code not in ("ml", "hi"):
        if code == "en":
            return {
                **plan,
                "readout": f"Selling price {value} each. Opening stock {qty}. Check the details and tap Confirm to save.",
            }
        return plan
    ml = code == "ml"
    title = f"{a['name']} ചേർക്കാം" if ml else f"{a['name']} जोड़ें"
    count = format_amount(qty, a["unit"], ml)
    cost = (
        domain.rs(domain.money(a["cost"], True))
        if a.get("cost") is not None
        else ("അറിയില്ല" if ml else "पता नहीं")
    )
    lines = [
        f"ഒന്നിന് {value} · ആദ്യ സ്റ്റോക്ക് {count}" if ml else f"एक का मूल्य {value} · शुरुआती स्टॉक {count}",
        f"വാങ്ങിയ വില · {cost}" if ml else f"खरीद की कीमत · {cost}",
    ]
    if a.get("expiry"):
        lines.append(("കാലാവധി · " if ml else "समाप्ति की तारीख · ") + a["expiry"])
    readout = (
        f"ഒന്നിന് {value}. സ്റ്റോക്കിൽ {qty} എണ്ണം. വിവരങ്ങൾ പരിശോധിച്ച് സേവ് ചെയ്യൂ."
        if ml
        else f"एक का मूल्य {value} है। स्टॉक में {qty} हैं। जानकारी जाँचकर सहेजें।"
    )
    return {
        **plan,
        "title": title,
        "lines": lines,
        "readout": readout,
        "original": "\n".join([plan["title"], *plan["lines"]]),
    }
