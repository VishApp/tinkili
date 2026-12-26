"""Daily event counts, independent of counter sales and the active order board."""

from collections import Counter

from app.shop.domain import day_after

BOARD_LIMIT = 40
EVENTS = {"order_placed": "createdAt", "order_packed": "readyAt", "order_collected": "completedAt"}


def _events(order, today):
    for key, field in EVENTS.items():
        if value := order.get(field):
            yield value[:10], key
    if order["status"] in {"ready", "completed"} and not order.get("readyAt"):
        first = order["createdAt"][:10]
        last = order["completedAt"][:10] if order.get("completedAt") else today
        if first == last:
            yield first, "order_packed"
        else:
            # With no ready timestamp, either side of midnight could be the packing day.
            date = max(first, day_after(today, -29))
            while date <= last:
                yield date, "undated"
                date = day_after(date, 1)


def archive(shop, order, today):
    # Retain only daily counts when the 40-order board evicts a closed order.
    archive = shop.setdefault("orderArchive", {})
    for date, key in _events(order, today):
        row = archive.setdefault(date, {})
        row[key] = row.get(key, 0) + 1
    cutoff = day_after(today, -29)
    shop["orderArchive"] = {dt: row for dt, row in archive.items() if dt >= cutoff}


def counts_for(shop, start, end, today):
    counts = Counter()
    for date, row in shop.get("orderArchive", {}).items():
        if start <= date <= end:
            counts.update(row)
    for order in shop["orders"].values():
        for date, key in _events(order, today):
            if start <= date <= end:
                counts[key] += 1
    return counts


def history_incomplete(shop):
    return shop.get("orderHistoryPartial", False) or (
        "orderArchive" not in shop and len(shop["orders"]) >= BOARD_LIMIT
    )
