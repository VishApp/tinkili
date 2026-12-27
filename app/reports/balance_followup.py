"""Recognize short, read-only references to a preceding balance report."""

import re
import unicodedata

_FIRST = "first पहला पहले पहली ആദ്യത്തെ ആദ്യം ആദ്യത്തേത് ഒന്നാമത്തെ ഒന്നാമത്തേത് ഒന്നാമൻ"
_ORDINALS = {
    word: n
    for n, names in (
        (1, _FIRST),
        (2, "second दूसरा दूसरे दूसरी രണ്ടാമത്തെ രണ്ടാമത്തേത് രണ്ടാമൻ"),
        (3, "third तीसरा तीसरे तीसरी മൂന്നാമത്തെ മൂന്നാമത്തേത്"),
        (4, "fourth चौथा चौथे चौथी നാലാമത്തെ നാലാമത്തേത്"),
        (5, "fifth पाँचवाँ पांचवें അഞ്ചാമത്തെ അഞ്ചാമത്തേത്"),
        (-1, "last आखिरी अंतिम അവസാനത്തെ അവസാനത്തേത്"),
    )
    for word in names.split()
}
_ORD = "|".join(map(re.escape, _ORDINALS))
_NAME = (
    r"(?:(?:what(?:'s| is| was)|who (?:is|was)) )?(?:(?:that |the )?person's |their |his |her |"
    r"(?:that |the )?(?:customer|supplier)'s |the |that )?(?:name|person)|"
    r"who (?:was|is) (?:it|that|he|she|(?:that |the )?(?:customer|supplier))|"
    r"(?:what (?:is|was) )?the name of (?:the |that )?(?:person|customer|supplier)|"
    r"(?:എന്താണ് |എന്തായിരുന്നു |എന്താ )?(?:(?:അയാളുടെ|അവരുടെ|അവന്റെ|അവളുടെ|ആളുടെ|ആളിന്റെ|"
    r"ആ വ്യക്തിയുടെ|ആ ആളുടെ|അവരുടേത്) )?പേര(?:്|ു|െന്താ(?:ണ്|യിരുന്നു)?|ാണ്|ാ)(?: (?:എന്ത്|എന്താ|എന്താണ്|എന്തായിരുന്നു|"
    r"എന്താ പറഞ്ഞത്|പറയൂ|പറയാമോ|പറഞ്ഞുതരാമോ|ഒന്ന് പറയാമോ))?|ആരായിരുന്നു|ആരാണത്|"
    r"(?:(?:उसका|उसकी|उनका|उस व्यक्ति का|उस ग्राहक का) )?नाम(?: क्या)?(?: है| था| बताओ| बताइए)?|"
    r"(?:(?:uska|unka) )?naam(?: kya)?(?: hai| tha| batao)?|(?:avarude |ayalude )?per(?:u)?(?: entha| enthaanu)?"
)
_NAMES = (
    r"(?:(?:what (?:are|were)|what're|what (?:are|were) all) )?(?:all |all of )?(?:the |their |those )?names|"
    r"who (?:are|were) they|who (?:all|else)|"
    r"(?:അവരുടെ |എല്ലാവരുടെയും |ആളുകളുടെ )?(?:പേരുകൾ|പേരുകള്|പേരുകളെല്ലാം)(?: എന്തൊക്കെ(?:യാണ്)?| ഏതൊക്കെ(?:യാണ്)?| ഒന്ന് പറയാമോ| പറയാമോ| പറയൂ)?|"
    r"(?:ആരൊക്കെ|ആരൊക്കെയാണ്|ആരൊക്കെയായിരുന്നു|ആരൊക്കെയാണവർ)|"
    r"(?:उनके|सबके|सभी के) नाम(?: क्या| क्या क्या)?(?: हैं| थे| बताओ| बताइए)?|कौन कौन(?: हैं| थे)?|"
    r"unke naam(?: kya)?(?: hain| the| batao)?"
)
_AMOUNT = (
    r"how much(?: (?:is|was) (?:that|it|due|left|outstanding|pending)| (?:does (?:he|she)|do they) owe(?: us| me)?|"
    r" (?:do i|do we) owe (?:them|him|her)| (?:did they|did he|did she) (?:request|ask for))?|"
    r"(?:(?:what(?:'s| is| was)) )?(?:their |his |her |the )?(?:amount|balance|amount due|outstanding amount)|"
    r"(?:അവർ |അയാൾ |അവരുടെ |ഇനി |അതിന് |അതെത്ര )?എത്ര(?:യാണ്|യാ|യായിരുന്നു| രൂപ(?:യാണ്|യാ|യായിരുന്നു)?| പണം)?"
    r"(?: തരാനുണ്ട്| തരാനുണ്ടായിരുന്നു| തരാനുള്ളത്| കിട്ടാനുണ്ട്| ബാക്കി(?:യുണ്ട്|യുള്ളത്|യാണ്)?| കൊടുക്കണം| ആണ്| ആയിരുന്നു)?|"
    r"(?:(?:उसका|उसके|उनका|उसने|उन्हें|उनसे|उससे) )?कितन(?:ा|े|ी)(?: पैसे| रुपये| रुपए| रकम)?"
    r"(?: देने| देना| लेना| लेने| बकाया| बाकी| उधार)?(?: बाकी)?(?: है| हैं| था| थे)?|"
    r"kitn[aei](?: paise| rupaye| baaki| udhaar)?(?: hai| hain| tha)?|ethra(?: roopa| rupa|yanu|ya)?"
)
_DUE = (
    r"when(?:'s| is| was) (?:it |that |the payment |their payment |the balance )?due|"
    r"when (?:should|will|must|can|do|does) (?:they|he|she|i|we) (?:need to )?pay(?: it)?|"
    r"(?:(?:what|when)(?:'s| is| was) )?(?:the |their |his |her )?due date|"
    r"(?:അവർ |അയാൾ |പണം |അവസാന തീയതി |തിരിച്ചടവ് |അടയ്ക്കേണ്ട തീയതി )?എന്ന(?:്|ാണ്|ാ|ത്തേക്ക്|ത്തേക്കാണ്)"
    r"(?: പണം)?(?: തരേണ്ടത്| തരും| അടയ്ക്കേണ്ടത്| അടക്കേണ്ടത്| കൊടുക്കേണ്ടത്| കൊടുക്കണം| തിരിച്ചടയ്ക്കേണ്ടത്| അവസാന തീയതി)?|"
    r"(?:ഡ്യൂ ഡേറ്റ്|അവസാന തീയതി|തിരിച്ചടയ്ക്കേണ്ട തീയതി)(?: എന്താണ്| ഏതാ| എപ്പോഴാണ്)?|"
    r"(?:(?:पैसे|भुगतान|उसे|उन्हें|उसको|हमको) )?कब(?: तक)?(?: पैसे)?(?: देने| देना| लेना| चुकाना| देगा| देंगे| मिलेगी| मिलेंगे)?(?: हैं| है)?|"
    r"(?:आखिरी तारीख|देय तारीख|ड्यू डेट)(?: क्या| कब)?(?: है)?|kab (?:dena|milega|tak)(?: hai)?"
)
_TOTAL = r"(?:how much |what is (?:the )?)?(?:in total|altogether|total|total amount)|ആകെ എത്ര(?: രൂപ|യാണ്)?|कुल कितना(?: है)?"


def parse(raw):
    text = unicodedata.normalize("NFC", raw.casefold()).replace("’", "'")
    text = " ".join(re.sub(r"[,?.!।？؟]", " ", text).split())
    text = re.sub(r"^(?:okay |ok |and |so |then |അപ്പോൾ |എന്നാൽ |और |तो )+", "", text)
    text = re.sub(
        r"^(?:please )?(?:(?:can|could|would) you )?(?:tell me |show me |give me |list |read out )?",
        "",
        text,
    )
    text = re.sub(r" (?:please|again|once more|exactly)$", "", text)
    text = re.sub(r"^(what (?:is|was|were|are)) like ", r"\1 ", text)
    group = r"(?:all )?(?:(?:my|our|the) )?"
    if re.fullmatch(rf"how much do {group}customers owe(?: us| me)?(?: in total)?", text):
        return "group", "customer"
    if re.fullmatch(rf"how much do (?:i|we) owe {group}suppliers(?: in total)?", text):
        return "group", "supplier"
    for role, choices in (
        (
            "customer",
            r"(?:the )?customers?|people who owe me|उधार लेने वाले|ग्राहक|കസ്റ്റമർ|കസ്റ്റമേഴ്സ്|ഉപഭോക്താക്കൾ|പണം തരാനുള്ളവർ",
        ),
        ("supplier", r"(?:the )?suppliers?|people i owe|सप्लायर|വിതരണക്കാർ|സപ്ലയർ|പണം കൊടുക്കാനുള്ളവർ"),
        ("pending", r"(?:pending )?(?:credit )?requests?|അപേക്ഷകൾ|अर्ज़ियाँ|अनुरोध"),
    ):
        if re.fullmatch(choices, text):
            return "scope", role
    if re.fullmatch(
        r"(?:what(?:'s| is| was) |tell me )?(?:their|his|her) name and (?:how much (?:do they|does he|does she) owe(?: me| us)?|(?:the |their )?(?:balance|amount))|"
        r"(?:അവരുടെ |അയാളുടെ )?പേരും (?:തുകയും|ബാക്കിയും|എത്ര (?:രൂപ )?തരാനുണ്ടെന്നും)(?: പറയാമോ| പറയൂ)?|"
        r"(?:उसका|उनका) नाम और (?:रकम|कितना (?:बकाया|बाकी) है)",
        text,
    ):
        return "details", None
    for kind, pattern in (
        ("names", _NAMES),
        ("name", _NAME),
        ("due", _DUE),
        ("total", _TOTAL),
        ("amount", _AMOUNT),
    ):
        if re.fullmatch(pattern, text):
            return kind, None
    selection = re.fullmatch(r"(?:how much|what) (?:does|do) (.+?) owe(?: me| us)?", text)
    if selection:
        text = selection[1]
    match = re.fullmatch(
        rf"(?:what about |how about |details (?:of|for) |എന്നാൽ |അപ്പോൾ )?(?:the )?"
        rf"({_ORD}|(?:number )?\d{{1,3}}(?:st|nd|rd|th)?)"
        r"(?: one| person| account| request| वाला| वाले| वाली| ആൾ| ആളുടെ| ആളെ| ആള്)?"
        r"(?: का क्या| का नाम| के बारे में बताओ| को दिखाओ| കാര്യം| ആരാണ്| പറയാമോ| കാണിക്കൂ| കുറിച്ച് പറയാമോ)?",
        text,
    )
    if match:
        token = match[1]
        # A standalone number could be a quantity or payment. Require an explicit selector.
        if text.isdecimal():
            return None
        index = _ORDINALS.get(token)
        if index is None:
            index = int(re.search(r"\d+", token)[0])
        return "ordinal", index
    return None


COPY = {
    "en": {
        "name": "Name",
        "names": "Names",
        "due": "Due date",
        "amount": "Amount",
        "choose": "Which one?",
        "pick": "Say the position, for example “the first one”.",
        "stale": "The list has changed. Check the latest list and choose again.",
        "invalid": "That entry isn’t on this list. Choose a position shown below.",
        "noDate": "No due date recorded",
        "request": "This is a request. No payment is due.",
        "promise": "Promised payment",
        "privacy": "The details are on screen.",
        "nameAudio": "The name is on screen.",
        "amountAudio": "The amount is on screen.",
        "dateAudio": "The due date is on screen.",
        "namesAudio": "The list of names is on screen.",
    },
    "ml": {
        "name": "പേര്",
        "names": "പേരുകൾ",
        "due": "അവസാന തീയതി",
        "amount": "തുക",
        "choose": "ആരെയാണ് ഉദ്ദേശിച്ചത്?",
        "pick": "പട്ടികയിലെ സ്ഥാനം പറയൂ. ഉദാഹരണത്തിന്, ആദ്യത്തെ ആൾ.",
        "stale": "പട്ടിക മാറിയിട്ടുണ്ട്. പുതിയ പട്ടിക നോക്കി വീണ്ടും തിരഞ്ഞെടുക്കൂ.",
        "invalid": "ആ സ്ഥാനം പട്ടികയിലില്ല. കാണുന്ന പട്ടികയിൽ നിന്ന് തിരഞ്ഞെടുക്കൂ.",
        "noDate": "അവസാന തീയതി രേഖപ്പെടുത്തിയിട്ടില്ല",
        "request": "ഇത് അപേക്ഷ മാത്രമാണ്. പണം അടയ്ക്കേണ്ടതില്ല.",
        "promise": "പണം തരാമെന്ന തീയതി",
        "privacy": "വിവരങ്ങൾ സ്ക്രീനിൽ കാണാം.",
        "nameAudio": "പേര് സ്ക്രീനിൽ കാണാം.",
        "amountAudio": "തുക സ്ക്രീനിൽ കാണാം.",
        "dateAudio": "അവസാന തീയതി സ്ക്രീനിൽ കാണാം.",
        "namesAudio": "പേരുകൾ സ്ക്രീനിൽ കാണാം.",
    },
    "hi": {
        "name": "नाम",
        "names": "नामों की सूची",
        "due": "भुगतान की तारीख",
        "amount": "रकम",
        "choose": "किसकी बात कर रहे हैं?",
        "pick": "सूची में उनका क्रम बताइए। जैसे, पहले वाले।",
        "stale": "सूची बदल गई है। नई सूची देखकर फिर से चुनिए।",
        "invalid": "यह क्रम सूची में नहीं है। दिख रही सूची में से चुनिए।",
        "noDate": "भुगतान की तारीख दर्ज नहीं है",
        "request": "यह केवल अनुरोध है। अभी भुगतान बाकी नहीं है।",
        "promise": "भुगतान का वादा",
        "privacy": "जानकारी स्क्रीन पर है।",
        "nameAudio": "नाम स्क्रीन पर है।",
        "amountAudio": "रकम स्क्रीन पर है।",
        "dateAudio": "भुगतान की तारीख स्क्रीन पर है।",
        "namesAudio": "नामों की सूची स्क्रीन पर है।",
    },
}


def named(text):
    """A partial match must not turn a longer, different name into a real account."""
    text = " ".join(unicodedata.normalize("NFC", text.casefold()).replace("’", "'").split()).strip(
        " .?!।"
    )
    text = re.sub(r"^(?:please )?(?:(?:can|could) you )?(?:tell me |show me |give me )?", "", text)
    patterns = (
        ("customer", r"(?:how much|what) (?:does|do) (.+?) owe(?: me| us)?"),
        ("supplier", r"(?:how much|what) do (?:i|we) owe (.+?)"),
        ("customer", r"(.+?) owes? (?:me|us) how much"),
        (
            "customer",
            r"(?:did|has|have) (.+?) (?:take|taken|buy on|bought on) (?:any )?credit(?: from (?:me|us|(?:our|the|my|this) shop))?",
        ),
        (None, r"(?:what(?:'s| is) )?(.+?)'s (?:debt|balance|credit)(?: amount)?"),
        (None, r"(.+?)(?:യുടെ|വിന്റെ|ന്റെ) (?:കടം|ബാക്കി|ഉധാരം|ക്രെഡിറ്റ്) എത്ര(?:യാണ്|യാ| രൂപ)?"),
        (None, r"(.+?) (?:का|की) (?:उधार|बकाया|बाकी) कितन[ाी](?: है)?"),
    )
    for scope, pattern in patterns:
        match = re.fullmatch(pattern, text)
        if not match:
            continue
        person = match[1].strip()
        if person in {
            "i",
            "we",
            "he",
            "she",
            "them",
            "they",
            "him",
            "her",
            "everyone",
            "anyone",
            "anybody",
            "someone",
            "somebody",
            "any customers",
            "any customer",
            "customers",
            "suppliers",
            "today",
            "yesterday",
            "this week",
            "this month",
            "this year",
            "അവർ",
            "അവൻ",
            "അവൾ",
            "അയാൾ",
            "അവരു",
            "അയാളു",
        }:
            return None
        return scope, person
    return None


def direction_conflict(text, scope):
    text = " ".join(re.sub(r"[,?.!।？؟]", " ", text.casefold()).split())
    if re.search(
        r"\bsupplier\b|\b(?:i|we) (?:owe|(?:need to )?pay)\b|കൊടുക്കണം|കൊടുക്കേണ്ടത്|उन्हें .*देना",
        text,
    ):
        return scope != "supplier"
    if re.search(
        r"\bcustomer\b|\b(?:they|he|she) (?:owe|(?:need to )?pay)\b|\bowes? (?:me|us)\b|"
        r"തരാനു|കിട്ടാനു|തരേണ്ടത്|തരും|ग्राहक|उनसे .*लेना",
        text,
    ):
        return scope != "customer"
    if re.search(r"\b(?:ask for|request)\b", text):
        return scope != "pending"
    return False
