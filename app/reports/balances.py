"""Current balances and open requests. Spoken summaries never include account details."""

from hashlib import sha256

from app.reports import balance_followup
from app.shop.domain import account, check, money, norm, rs

# Amounts stay next to their account on the screen. Only the count is spoken.
_LABELS = {
    "en": (
        "Customers who owe you",
        "Suppliers you owe",
        "Pending credit requests",
        "Current balances",
        "No outstanding balance",
        "None pending",
        "Due",
        "Total",
        "The count is {n}. Details are on screen.",
    ),
    "ml": (
        "പണം തരാനുള്ള ഉപഭോക്താക്കൾ",
        "പണം കൊടുക്കാനുള്ള വിതരണക്കാർ",
        "തീരുമാനമാകാത്ത കടം അഭ്യർത്ഥനകൾ",
        "ഇപ്പോഴത്തെ കടബാക്കി",
        "നിലവിൽ പണം ബാക്കിയില്ല",
        "അപേക്ഷകൾ ഒന്നുമില്ല",
        "അവസാന തീയതി",
        "ആകെ",
        "എണ്ണം {n}. കൂടുതൽ വിവരങ്ങൾ സ്ക്രീനിൽ കാണാം.",
    ),
    "hi": (
        "जिन ग्राहकों से पैसे लेने हैं",
        "जिन सप्लायर को पैसे देने हैं",
        "उधार के लंबित अनुरोध",
        "मौजूदा बकाया",
        "अभी कोई बकाया नहीं है",
        "कोई अनुरोध बाकी नहीं है",
        "तारीख",
        "कुल",
        "संख्या {n} है। जानकारी स्क्रीन पर है।",
    ),
    "bn": (
        "যাঁদের কাছে টাকা পাওনা",
        "যে সরবরাহকারীদের টাকা দিতে হবে",
        "বাকির আবেদন",
        "বর্তমান বকেয়া",
        "কোনও বকেয়া নেই",
        "কোনও আবেদন নেই",
        "তারিখ",
        "মোট",
        "সংখ্যা {n}। বিস্তারিত স্ক্রিনে দেখুন।",
    ),
    "ta": (
        "பணம் தர வேண்டிய வாடிக்கையாளர்கள்",
        "பணம் கொடுக்க வேண்டிய சப்ளையர்கள்",
        "நிலுவையில் உள்ள கடன் கோரிக்கைகள்",
        "தற்போதைய நிலுவை",
        "நிலுவை இல்லை",
        "கோரிக்கைகள் இல்லை",
        "கடைசி நாள்",
        "மொத்தம்",
        "எண்ணிக்கை {n}. விவரங்கள் திரையில் உள்ளன.",
    ),
    "te": (
        "డబ్బు ఇవ్వాల్సిన కస్టమర్లు",
        "మనం డబ్బు చెల్లించాల్సిన సరఫరాదారులు",
        "పెండింగ్‌లో ఉన్న అప్పు అభ్యర్థనలు",
        "ప్రస్తుత బకాయిలు",
        "బకాయిలు లేవు",
        "అభ్యర్థనలు లేవు",
        "గడువు",
        "మొత్తం",
        "సంఖ్య {n}. వివరాలు స్క్రీన్‌పై ఉన్నాయి.",
    ),
    "kn": (
        "ಹಣ ಕೊಡಬೇಕಾದ ಗ್ರಾಹಕರು",
        "ನಾವು ಹಣ ಕೊಡಬೇಕಾದ ಪೂರೈಕೆದಾರರು",
        "ಬಾಕಿ ಇರುವ ಸಾಲದ ವಿನಂತಿಗಳು",
        "ಈಗಿನ ಬಾಕಿ",
        "ಯಾವುದೇ ಬಾಕಿ ಇಲ್ಲ",
        "ವಿನಂತಿಗಳಿಲ್ಲ",
        "ಗಡುವು",
        "ಒಟ್ಟು",
        "ಸಂಖ್ಯೆ {n}. ವಿವರಗಳು ಪರದೆಯ ಮೇಲೆ ಇವೆ.",
    ),
    "gu": (
        "પૈસા ચૂકવવાના બાકી હોય તેવા ગ્રાહકો",
        "જે સપ્લાયરોને પૈસા આપવાના છે",
        "બાકી ઉધાર વિનંતીઓ",
        "હાલની બાકી રકમ",
        "કંઈ બાકી નથી",
        "કોઈ વિનંતી બાકી નથી",
        "તારીખ",
        "કુલ",
        "સંખ્યા {n} છે. વિગતો સ્ક્રીન પર જુઓ.",
    ),
    "mr": (
        "पैसे देणे बाकी असलेले ग्राहक",
        "ज्यांना पैसे द्यायचे आहेत असे पुरवठादार",
        "प्रलंबित उधारीच्या विनंत्या",
        "सध्याची थकबाकी",
        "काहीही बाकी नाही",
        "विनंत्या बाकी नाहीत",
        "मुदत",
        "एकूण",
        "संख्या {n} आहे. तपशील स्क्रीनवर पाहा.",
    ),
    "od": (
        "ବାକି ରଖିଥିବା ଗ୍ରାହକ",
        "ଯେଉଁ ଯୋଗାଣକାରୀଙ୍କୁ ଟଙ୍କା ଦେବାକୁ ଅଛି",
        "ବାକି ଅନୁରୋଧ",
        "ବର୍ତ୍ତମାନର ବକେୟା",
        "କିଛି ବାକି ନାହିଁ",
        "ଅନୁରୋଧ ନାହିଁ",
        "ତାରିଖ",
        "ମୋଟ",
        "ସଂଖ୍ୟା {n}। ବିବରଣୀ ସ୍କ୍ରିନ୍‌ରେ ଦେଖନ୍ତୁ।",
    ),
    "pa": (
        "ਜਿਨ੍ਹਾਂ ਗਾਹਕਾਂ ਤੋਂ ਪੈਸੇ ਲੈਣੇ ਹਨ",
        "ਜਿਨ੍ਹਾਂ ਸਪਲਾਇਰਾਂ ਨੂੰ ਪੈਸੇ ਦੇਣੇ ਹਨ",
        "ਉਧਾਰ ਦੀਆਂ ਬਾਕੀ ਬੇਨਤੀਆਂ",
        "ਮੌਜੂਦਾ ਬਕਾਇਆ",
        "ਕੋਈ ਬਕਾਇਆ ਨਹੀਂ",
        "ਕੋਈ ਬੇਨਤੀ ਨਹੀਂ",
        "ਤਾਰੀਖ",
        "ਕੁੱਲ",
        "ਗਿਣਤੀ {n} ਹੈ। ਵੇਰਵਾ ਸਕ੍ਰੀਨ ’ਤੇ ਦੇਖੋ।",
    ),
}


def report(shop, action, lang):
    scope = action.get("scope")
    check(scope in (None, "supplier", "customer", "pending"), "Choose a balance type.")
    roles = [r for r in ("customer", "supplier") if action.get(r)]
    check(len(roles) < 2 and not (roles and scope), "Ask about one account at a time.")
    if roles:
        scope = roles[0]
        accounts = [account(shop, scope, action[scope])]
    else:
        accounts = shop["accounts"].values()
    groups = {
        role: [
            (a["name"], a["balance"], a["due"])
            for a in accounts
            if a["kind"] == role and (a["balance"] > 0 or roles)
        ]
        for role in ("customer", "supplier")
    }
    groups["pending"] = [(a["name"], a["amount"], None) for a in shop["creditRequests"].values()]
    if scope:
        groups = {scope: groups[scope]}

    def render(code):
        customer, supplier, pending, title, none, empty, due, total, count = _LABELS[code]
        heading = dict(customer=customer, supplier=supplier, pending=pending)
        lines, audio = [], []
        for role, entries in groups.items():
            if not scope and not entries:
                continue
            label = heading[role]
            amount = rs(sum(e[1] for e in entries))
            notice = empty if role == "pending" else none
            summary = f"{total} {amount}" if entries else notice
            lines.append((f"{label} ({len(entries)}) · " if not scope else "") + summary)
            for name, balance, date in entries:
                lines.append(f"{name} · {rs(balance)}" + (f" · {due} {date}" if date else ""))
            n = len(entries)
            if role == "customer" and code == "ml":
                audio.append(
                    (
                        "ഒരു ഉപഭോക്താവിൽ നിന്ന് പണം കിട്ടാനുണ്ട്."
                        if n == 1
                        else f"{n} ഉപഭോക്താക്കളിൽ നിന്ന് പണം കിട്ടാനുണ്ട്."
                    )
                    if n
                    else "ഇപ്പോൾ ഒരു ഉപഭോക്താവും പണം തരാനില്ല."
                )
            elif role == "customer" and code == "en":
                audio.append(
                    (f"{n} customers owe you money." if n != 1 else "One customer owes you money.")
                    if n
                    else "No customers owe you money."
                )
            elif role == "customer" and code == "hi":
                audio.append(
                    ("एक ग्राहक से पैसे लेने बाकी हैं।" if n == 1 else f"{n} ग्राहकों से पैसे लेने बाकी हैं।")
                    if n
                    else "किसी ग्राहक का उधार बाकी नहीं है।"
                )
            else:
                audio.append(label + ". " + (count.format(n=n) if n else notice))
        return heading.get(scope, title), lines or [none], " ".join(audio) or none

    code = lang.lower().split("-")[0]
    code = {"hinglish": "hi", "or": "od"}.get(code, code)
    title, lines, audio = render(code if code in _LABELS else "en")
    result = dict(
        kind="answer",
        title=title,
        lines=lines,
        tab="credit",
        period="day",
        context=_context(shop, scope, accounts[0] if roles else None),
    )
    if code in _LABELS:
        if code != "en":
            original, rows, _ = render("en")
            result["original"] = "\n".join([original, *rows])
        if roles:
            audio = (
                _words(code)["privacy"]
                if code in balance_followup.COPY
                else _LABELS[code][-1].format(n=1)
            )
        result.update(privateSummary=True, readout=audio)
    return result


# Keep personal details out of translation requests as well as speech.
_PAYMENT = {
    "ml": ("പണം സ്വീകരിക്കുക", "പണം നൽകുക", "ബാക്കി", "പണം കൈമാറില്ല. കണക്കിൽ മാത്രം രേഖപ്പെടുത്തും."),
    "hi": ("पैसे लें", "भुगतान करें", "बाकी", "सिर्फ़ हिसाब दर्ज होगा। पैसे नहीं भेजे जाएँगे।"),
    "bn": ("টাকা নিন", "টাকা দিন", "বাকি", "শুধু হিসাব লেখা হবে। টাকা পাঠানো হবে না।"),
    "gu": ("પૈસા લો", "ચુકવણી કરો", "બાકી", "માત્ર નોંધ થશે. પૈસા મોકલવામાં નહીં આવે."),
    "kn": ("ಹಣ ಪಡೆಯಿರಿ", "ಪಾವತಿಸಿ", "ಬಾಕಿ", "ಲೆಕ್ಕ ಮಾತ್ರ ದಾಖಲಾಗುತ್ತದೆ. ಹಣ ವರ್ಗಾವಣೆ ಆಗುವುದಿಲ್ಲ."),
    "mr": ("पैसे घ्या", "पैसे द्या", "बाकी", "फक्त नोंद होईल. पैसे पाठवले जाणार नाहीत."),
    "od": ("ଟଙ୍କା ନିଅନ୍ତୁ", "ଟଙ୍କା ଦିଅନ୍ତୁ", "ବାକି", "କେବଳ ହିସାବ ଲେଖାଯିବ। ଟଙ୍କା ପଠାଯିବ ନାହିଁ।"),
    "pa": ("ਪੈਸੇ ਲਓ", "ਭੁਗਤਾਨ ਕਰੋ", "ਬਾਕੀ", "ਸਿਰਫ਼ ਹਿਸਾਬ ਦਰਜ ਹੋਵੇਗਾ। ਪੈਸੇ ਨਹੀਂ ਭੇਜੇ ਜਾਣਗੇ।"),
    "ta": ("பணம் பெறவும்", "பணம் செலுத்தவும்", "மீதி", "கணக்கு மட்டும் பதிவாகும். பணம் அனுப்பப்படாது."),
    "te": ("డబ్బు తీసుకోండి", "చెల్లించండి", "మిగిలినది", "లెక్క మాత్రమే నమోదవుతుంది. డబ్బు పంపబడదు."),
}


def payment_review(plan, shop, code):
    if code not in _PAYMENT:
        return plan
    incoming, outgoing, left, notice = _PAYMENT[code]
    action = plan["action"]
    role = "supplier" if action.get("supplier") else "customer"
    record = account(shop, role, action[role])
    amount = money(action["amount"])
    method = action.get("method", "cash").upper()
    return {
        **plan,
        "title": f"{incoming if role == 'customer' else outgoing} · {record['name']} · {rs(amount)}",
        "lines": [f"{method} · {left} {rs(record['balance'] - amount)}", notice],
        "original": "\n".join([plan["title"], *plan["lines"]]),
    }


def _reference(entry):
    # Demo ledger IDs can themselves be names. Never echo those IDs into the conversation.
    return sha256(f"tinkili:credit:{entry['kind']}:{entry['id']}".encode()).hexdigest()[:32]


def _context(shop, scope, contact=None):
    context = dict(kind="credit", period="day", revision=shop["revision"])
    if scope:
        context["scope"] = scope
    if contact is not None and scope in ("customer", "supplier"):
        context["account"] = _reference(contact)
    return context


def _words(code):
    return balance_followup.COPY.get(code, balance_followup.COPY["en"])


def _rows(shop, scope):
    rows = [
        (kind, entry)
        for kind in ("customer", "supplier")
        if scope in (None, kind)
        for entry in shop["accounts"].values()
        if entry["kind"] == kind and entry["balance"] > 0
    ]
    if scope in (None, "pending"):
        rows.extend(("pending", entry) for entry in shop["creditRequests"].values())
    return rows


_PROMPTS = {
    "en": {
        "direction": "Do you mean customers who owe you, or suppliers you owe?",
        "unknown": "Which account? Use one full name exactly as it appears in Credit.",
    },
    "ml": {
        "direction": "നിങ്ങൾക്ക് പണം തരാനുള്ള ഉപഭോക്താക്കളെയാണോ, നിങ്ങൾ പണം കൊടുക്കാനുള്ള വിതരണക്കാരെയാണോ ഉദ്ദേശിച്ചത്?",
        "unknown": "ഏത് അക്കൗണ്ടാണ്? കടപ്പട്ടികയിൽ കാണുന്ന മുഴുവൻ പേര് പറയൂ.",
    },
    "hi": {
        "direction": "जिन ग्राहकों से पैसे लेने हैं या जिन सप्लायर को पैसे देने हैं?",
        "unknown": "किसका खाता? उधार की सूची में दर्ज एक पूरा नाम बताइए।",
    },
}


def _answer(shop, lang, scope, intent, entries, *, prompt=None, speak=True):
    def render(code):
        words = _words(code)
        labels = _LABELS[code]
        names = [e["name"] for _, e in entries]
        if not scope:
            roles = dict(zip(("customer", "supplier", "pending"), labels[:3], strict=True))
            names = [f"{e['name']} · {roles[role]}" for role, e in entries]
        numbered = [f"{i}. {name}" for i, name in enumerate(names, 1)]
        if prompt:
            message = _PROMPTS.get(code, _PROMPTS["en"]).get(prompt, words.get(prompt))
            if prompt == "invalid" and len(entries) == 1:
                message = {
                    "en": "There is only one person on this list.",
                    "ml": "ഈ പട്ടികയിൽ ഒരാൾ മാത്രമേയുള്ളൂ.",
                    "hi": "इस सूची में सिर्फ़ एक व्यक्ति है।",
                }.get(code, message)
            return words["choose"], [message, *numbered], message
        if intent == "names":
            return words["names"], numbered, words["namesAudio"]
        role, row = entries[0]
        if intent == "name":
            return words["name"], [row["name"]], words["nameAudio"]
        amount = rs(row["amount"] if role == "pending" else row["balance"])
        if intent == "amount":
            return words["amount"], [f"{row['name']} · {amount}"], words["amountAudio"]
        if intent == "due":
            date = row.get("due")
            missing = words["request"] if role == "pending" else words["noDate"]
            lines = [f"{row['name']} · {date or missing}"]
            if row.get("promise"):
                lines.append(f"{words['promise']} · {row['promise']}")
            return words["due"], lines, words["dateAudio"] if date else missing
        title = labels[("customer", "supplier", "pending").index(role)]
        lines = [f"{row['name']} · {amount}"]
        if row.get("due"):
            lines.append(f"{labels[6]} · {row['due']}")
        return title, lines, words["privacy"]

    code = lang.lower().replace("_", "-").split("-")[0]
    code = {"hinglish": "hi", "or": "od"}.get(code, code)
    title, lines, audio = render(code if code in _LABELS else "en")
    result = dict(
        kind="clarify" if prompt else "answer", title=title, lines=lines, tab="credit", period="day"
    )
    if prompt != "unknown":
        selected = entries[0][1] if not prompt and len(entries) == 1 else None
        result["context"] = _context(shop, scope, selected)
    if speak:
        if not prompt and code in _LABELS and code not in balance_followup.COPY:
            audio = _LABELS[code][-1].format(n=len(entries))
        result.update(privateSummary=True, readout=audio)
    if code in _LABELS and code != "en":
        english, original, _ = render("en")
        result["original"] = "\n".join([english, *original])
    return result


def follow_up(text, context, shop, lang):
    """Resolve references against the authorized snapshot, never a previously rendered answer."""
    ctx = context.model_dump() if hasattr(context, "model_dump") else (context or {})
    active = ctx.get("kind") == "credit"
    parsed = balance_followup.parse(text)
    if parsed and parsed[0] == "group":
        return report(shop, {"scope": parsed[1]}, lang)
    if not parsed and (named := balance_followup.named(text)):
        role, person = named
        matched = [
            e
            for e in shop["accounts"].values()
            if (not role or e["kind"] == role)
            and any(norm(label) == norm(person) for label in [e["name"], *e.get("aliases", [])])
        ]
        if len(matched) != 1:
            return _answer(shop, lang, role, None, [], prompt="unknown", speak=active)
        row = matched[0]
        return _answer(shop, lang, row["kind"], "amount", [(row["kind"], row)])
    if not parsed:
        return None
    intent, value = parsed
    if intent == "direction":
        return _answer(shop, lang, None, intent, [], prompt="direction")
    if not active:
        if intent == "details":
            return _answer(shop, lang, None, intent, [], prompt="unknown", speak=False)
        return None
    if intent == "scope":
        return report(shop, {"scope": value}, lang)
    scope, ref = ctx.get("scope"), ctx.get("account")
    if balance_followup.direction_conflict(text, scope):
        return _answer(shop, lang, None, intent, [], prompt="direction")
    rows = _rows(shop, scope)
    if ref:
        matched = [
            e for e in shop["accounts"].values() if e["kind"] == scope and _reference(e) == ref
        ]
        if len(matched) != 1:
            return _answer(shop, lang, scope, intent, [], prompt="unknown")
        if intent != "ordinal":
            rows = [(scope, matched[0])]
    if ctx.get("revision") != shop["revision"] and (ref or intent not in ("names", "total")):
        return _answer(shop, lang, scope, intent, _rows(shop, scope), prompt="stale")
    if not rows or (intent == "total" and not ref):
        return report(shop, {"scope": scope}, lang)
    if intent == "names":
        return _answer(shop, lang, scope, intent, rows)
    if intent == "ordinal":
        if value != -1 and not 1 <= value <= len(rows):
            return _answer(shop, lang, scope, intent, rows, prompt="invalid")
        rows = [rows[-1 if value == -1 else value - 1]]
    if len(rows) != 1:
        return _answer(shop, lang, scope, intent, rows, prompt="pick")
    return _answer(shop, lang, rows[0][0], intent, rows)
