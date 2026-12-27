"""Storefront names and public product labels."""

STORES = {
    "lakshmi": "Lakshmi Stores",
    "green": "Green Basket",
    "nila": "Nila Bakery",
    "daily": "Daily Mart",
}


def product_labels(p):
    labels = p.get("demoLabels")
    if labels and labels["name"] == p["name"] and labels["unit"] == p["unit"]:
        return labels["terms"]
    return []


def store_name(s):
    return STORES[s["storeKey"]] if "storeKey" in s else s.get("storeName") or "Pickup shop"
