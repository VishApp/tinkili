"""Local delivery prompts and readouts. Keep supplier names and amounts out of playback."""

import re

from app.assistant.lexicon import LABELS
from app.assistant.sarvam import language_code

_PROMPTS = {
    "en": {
        "title": "Receive stock",
        "packSize": "{name} · How many selling units are in each {package}?",
        "qty": "How many {unit} of {name} arrived?",
        "cost": "What did one {name} cost?",
        "payment": "How much did you pay for {qty} × {name}? Say the amount, “unpaid” or “paid in full”.",
        "supplier": "Which supplier is owed the balance? Say “from” and their name.",
    },
    "ml": {
        "title": "സ്റ്റോക്ക് ചേർക്കാം",
        "packSize": "ഒരു പാക്കറ്റിൽ എത്ര {name} ഉണ്ട്?",
        "qty": "{name} എത്ര എണ്ണം വന്നു?",
        "cost": "{name} ഒന്നിന്റെ വാങ്ങിയ വില എത്രയാണ്?",
        "payment": "{name} {qty} എണ്ണത്തിന് എത്ര രൂപ കൊടുത്തു? കൊടുത്തിട്ടില്ലെങ്കിൽ പൂജ്യം പറയൂ.",
        "supplier": "ആർക്കാണ് ബാക്കി കൊടുക്കേണ്ടത്? വിതരണക്കാരന്റെ പേര് പറയൂ.",
    },
    "hi": {
        "title": "स्टॉक जोड़ें",
        "packSize": "एक पैक में कितने {name} हैं?",
        "qty": "{name} कितनी इकाइयाँ आईं?",
        "cost": "{name} की एक इकाई कितने में खरीदी?",
        "payment": "{name} की {qty} इकाइयों के लिए कितने रुपये दिए? अभी नहीं दिए तो शून्य कहें।",
        "supplier": "किस सप्लायर को पैसे देने हैं? उनका नाम बताइए।",
    },
}


def _name(name, code):
    if name in LABELS["en"][:3]:
        return LABELS[code][LABELS["en"].index(name)]
    return name


def guide(field, action, product, lang):
    def render(code):
        prompts = _PROMPTS[code]
        prompt = prompts[field].format(
            name=_name(product["name"], code),
            unit={"pack": "packets", "loaf": "loaves", "box": "boxes"}.get(
                product["unit"], "units"
            ),
            qty=action.get("qty"),
            selling=product["unit"],
            package=action.get("_pack", {}).get("unit"),
        )
        result = {"kind": "guide", "title": prompts["title"], "lines": [prompt]}
        if pack := action.get("_pack"):
            result["form"] = {
                "facts": [product["name"], f"{pack['count']} × {pack['unit']}",
                          *([action["expiry"]] if action.get("expiry") else [])],
                "fields": [{"type": "number", "label": prompt, "min": 1, "max": 1000000 // pack["count"]}],
            }
        return result

    code = language_code(lang).split("-")[0]
    english = render("en")
    if code not in {"ml", "hi"}:
        return english
    return {**render(code), "original": "\n".join([english["title"], *english["lines"]])}


def review(plan, lang):
    code = language_code(lang).split("-")[0]
    if code not in {"ml", "hi"}:
        return plan
    ml = code == "ml"
    qty = plan["action"]["qty"]
    name = _name(plan["title"].split(" × ", 1)[1], code)
    title = f"{name} · {qty} എണ്ണം ചേർക്കാം" if ml else f"{name} · {qty} इकाइयाँ जोड़ें"
    before, *details = plan["lines"]
    lines = [before.removesuffix(" available") + (" ലഭ്യമാണ്" if ml else " उपलब्ध")]
    for line in details:
        if line.startswith("Expiry · "):
            line = ("കാലാവധി" if ml else "समाप्ति") + line[6:]
        elif line == "Purchase cost unknown":
            line = "വാങ്ങിയ വില ലഭ്യമല്ല" if ml else "खरीद मूल्य अज्ञात है"
        elif line.startswith("₹") and " each · " in line:
            line = line.replace(" each · ", " വീതം · " if ml else " प्रति इकाई · ")
            line = line.replace(" total · ", " ആകെ · " if ml else " कुल · ")
            line = line.replace(
                "Payment not recorded",
                "പണമടച്ചതായി രേഖപ്പെടുത്തിയിട്ടില്ല" if ml else "भुगतान दर्ज नहीं किया",
            )
            line = line.replace(" paid", " കൊടുത്തു" if ml else " दिए")
        elif re.search(r"₹[\d,.]+ outstanding", line):
            line = line.replace(" outstanding", " ബാക്കി" if ml else " बकाया")
            line = line.replace(" · due ", " · തീയതി " if ml else " · तारीख ")
        lines.append(line)
    return {
        **plan,
        "title": title,
        "lines": lines,
        "original": "\n".join([plan["title"], *plan["lines"]]),
    }
