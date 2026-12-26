"""Opening stock and public search labels for sample shops only."""

from app.assistant.lexicon import LABELS

STOCK = {
    "lakshmi": [
        (
            "milk",
            "Milk",
            "pack",
            28,
            25,
            9,
            ["blue milk", "milk 500ml", "Milma 500 ml", "Milma milk 500 ml"],
            "B2",
            3,
        ),
        ("bread", "Bread", "loaf", 40, 29, 6, ["white bread"], "B1", 2),
        ("eggs", "Eggs", "piece", 7, 5, 30, [], "C1", 10),
        ("rice", "Rice", "kg", 60, 52, 35, [], "A1", 90),
        ("tea", "Tea", "box", 120, 95, 8, [], "A2", 120),
        ("oil", "Coconut oil 500ml", "bottle", 110, 90, 6, [], "C2", 150),
        ("biscuits", "Biscuits", "pack", 10, 8, 25, [], "D1", 50),
    ],
    "green": [
        ("banana", "Bananas", "dozen", 55, 42, 11, [], "F1", 5),
        ("tomato", "Tomatoes", "kg", 35, 24, 8, [], "F2", 4),
        ("eggs", "Eggs", "piece", 8, 6, 23, [], "F3", 10),
        ("potato", "Potatoes", "kg", 38, 27, 18, [], "F4", 12),
        ("onion", "Onions", "kg", 45, 33, 14, [], "F5", 15),
        ("milk", "Milk", "pack", 30, 27, 4, [], "B1", 3),
    ],
    "nila": [
        ("bread", "Bread", "loaf", 36, 25, 9, ["white bread"], "B1", 3),
        ("bun", "Milk buns", "pack", 35, 27, 5, [], "B2", 3),
        ("biscuits", "Biscuits", "pack", 15, 10, 18, [], "B3", 12),
        ("cake", "Plum cake", "box", 185, 151, 4, [], "B4", 8),
        ("eggs", "Eggs", "piece", 7, 5, 24, [], "C1", 10),
    ],
    "daily": [
        ("rice", "Rice", "kg", 58, 50, 19, [], "A1", 90),
        ("milk", "Milk", "pack", 26, 24, 14, [], "B2", 3),
        ("bread", "Bread", "loaf", 42, 32, 7, ["white bread"], "B1", 2),
        ("tea", "Tea", "box", 115, 94, 6, [], "A2", 120),
        ("sugar", "Sugar", "kg", 48, 42, 17, [], "A3", 100),
        ("salt", "Salt", "pack", 24, 17, 22, [], "A4", 150),
    ],
}

_TERMS = {
    "milk": [
        "dudh",
        "doodh",
        "दूध",
        "मिल्क",
        "പാൽ",
        "പാലിന്റെ",
        "പാലിന്",
        "പാലിൽ",
        "പാലു",
        "പാലും",
        "മിൽക്ക്",
        "മിൽക്കിന്റെ",
        "മില്ക്",
        "മിൽക്കു",
        "paal",
        "paalinte",
    ],
    "bread": ["breads", "ब्रेड", "ബ്രെഡ്", "ബ്രെഡിന്റെ", "ബ്രെഡും", "ബ്രഡും", "ബ്രഡ്", "ബ്രഡിന്റെ"],
    "eggs": ["egg", "anda", "ande", "अंडे", "മുട്ട", "മുട്ടയുടെ", "മുട്ടയും"],
    "rice": ["chawal", "चावल", "അരി", "ചോറ്", "അരിയുടെ"],
    "tea": ["chai", "चाय", "ചായ", "ചായപ്പൊടി"],
    "oil": ["വെളിച്ചെണ്ണ", "नारियल तेल", "coconut oil", "oil"],
    "biscuits": ["biscuit", "biskut", "बिस्कुट", "ബിസ്കറ്റ്"],
    "banana": ["banana", "പഴം", "केला"],
    "tomato": ["tomato", "തക്കാളി", "टमाटर"],
    "onion": ["onion", "സവാള", "प्याज"],
    "potato": ["potato", "ഉരുളക്കിഴങ്ങ്", "आलू"],
    "bun": ["bun", "buns", "milk bun"],
    "cake": ["cake"],
    "sugar": ["പഞ്ചസാര", "चीनी"],
    "salt": ["ഉപ്പ്", "नमक"],
}


for index, sku in enumerate(("milk", "bread", "eggs")):
    _TERMS[sku].extend(labels[index] for labels in LABELS.values())


def hydrate_demo_labels(s):
    """Attach search labels to unmodified sample SKUs, including existing demo sessions."""
    for sku, name, unit, *_ in STOCK.get(s.get("storeKey"), ()):
        p = s["products"].get(sku)
        if not p or "demoLabels" in p or (p["id"], p["name"], p["unit"]) != (sku, name, unit):
            continue
        terms = dict.fromkeys(word for word in _TERMS[sku] if word.casefold() != name.casefold())
        p["demoLabels"] = {"name": name, "unit": unit, "terms": list(terms)}
