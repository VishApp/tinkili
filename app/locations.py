"""Public storefront names and opening stock for the isolated pickup shops."""

STORES = {
    "lakshmi": "Lakshmi Stores",
    "green": "Green Basket",
    "nila": "Nila Bakery",
    "daily": "Daily Mart",
}

STOCK = {
    "green": [
        ("banana", "Bananas", "dozen", 55, 42, 11, ["banana"], "F1", 5),
        ("tomato", "Tomatoes", "kg", 35, 24, 8, ["tomato"], "F2", 4),
        ("eggs", "Eggs", "piece", 8, 6, 23, ["egg"], "F3", 10),
        ("potato", "Potatoes", "kg", 38, 27, 18, ["potato"], "F4", 12),
        ("onion", "Onions", "kg", 45, 33, 14, ["onion"], "F5", 15),
        ("milk", "Milk", "pack", 30, 27, 4, ["doodh"], "B1", 3),
    ],
    "nila": [
        ("bread", "Bread", "loaf", 36, 25, 9, ["white bread"], "B1", 3),
        ("bun", "Milk buns", "pack", 35, 27, 5, ["bun", "buns"], "B2", 3),
        ("biscuits", "Biscuits", "pack", 15, 10, 18, ["biscuit"], "B3", 12),
        ("cake", "Plum cake", "box", 185, 151, 4, ["cake"], "B4", 8),
        ("eggs", "Eggs", "piece", 7, 5, 24, ["egg"], "C1", 10),
    ],
    "daily": [
        ("rice", "Rice", "kg", 58, 50, 19, [], "A1", 90),
        ("milk", "Milk", "pack", 26, 24, 14, ["doodh"], "B2", 3),
        ("bread", "Bread", "loaf", 42, 32, 7, ["white bread"], "B1", 2),
        ("tea", "Tea", "box", 115, 94, 6, [], "A2", 120),
        ("sugar", "Sugar", "kg", 48, 42, 17, [], "A3", 100),
        ("salt", "Salt", "pack", 24, 17, 22, [], "A4", 150),
    ],
}


def store_name(s):
    return STORES[s.get("storeKey", "lakshmi")]
