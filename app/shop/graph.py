"""Read product relationships from one authorized shop. No global or cross-shop index."""

from collections import Counter, defaultdict

from app.shop.locations import product_labels


def linked(product, relation):
    links = product.setdefault("relations", {})
    links[relation] = links.get(relation, 0) + 1


def subgraph(shop, item_ids, *, expand=False):
    """Project selected SKU neighbourhoods without account, alias, or order text.

    Pickup edges cover only the retained board. Daily unit totals already include
    collected pickups. Unrecorded supplier and credit relationships remain absent.
    """
    requested = set(item_ids)
    products = {k: p for k, p in shop["products"].items() if k in requested}
    if not products:
        return {}
    orders = defaultdict(Counter)
    together = defaultdict(Counter)
    for order in shop.get("orders", {}).values():
        state = order["status"]
        basket = {
            row["item"]
            for row in order["items"]
            if row["item"] in (shop["products"] if expand else products)
        }
        for sku in basket & requested:
            orders[sku][state] += 1
            if state == "completed":
                together[sku].update(basket - {sku})

    result = {}
    for sku, p in products.items():
        aliases = {*p.get("aliases", ()), *product_labels(p)}
        sales = [d["units"].get(sku, 0) for d in shop["days"].values()]
        row = {
            "aliases": len(aliases),
            "soldUnits": sum(sales),
            "saleDays": sum(x > 0 for x in sales),
        }
        if orders[sku]:
            row["boardOrders"] = dict(orders[sku])
        if together[sku]:
            row["boughtTogether"] = dict(together[sku].most_common(5))
        for key in ("supplierDeliveries", "supplierCreditDeliveries", "creditBills"):
            if count := p.get("relations", {}).get(key):
                row[key] = count
        result[sku] = row
    return result
