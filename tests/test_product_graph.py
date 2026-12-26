import json
from copy import deepcopy

from app.shop import domain, graph, transactions

DAY = "2027-01-03"


def test_scoped_edges_do_not_disclose_ledger_aliases_customers_or_payment_data():
    shop = domain.start(True, DAY)
    shop["products"]["milk"]["aliases"].append("private name")
    shop["orders"] = {
        key: dict(
            status=status,
            items=[dict(item=sku, qty=2) for sku in ("milk", "bread", "rice")],
            customer="private buyer",
            pin="8624",
            payment="pay_secret",
        )
        for key, status in [("secret-a", "completed"), ("secret-b", "declined")]
    }
    before = deepcopy(shop)
    links = graph.subgraph(shop, ["milk", "bread", "nonexistent"])
    assert set(links) == {"milk", "bread"}
    assert links["milk"]["soldUnits"] == 360
    assert links["milk"]["saleDays"] == 30
    assert links["milk"]["boardOrders"] == {"completed": 1, "declined": 1}
    assert links["milk"]["boughtTogether"] == {"bread": 1}
    assert "boughtTogether" not in graph.subgraph(shop, ["milk"])["milk"]
    assert graph.subgraph(shop, []) == {}
    assert graph.subgraph(domain.start(False, DAY), ["milk"]) == {}
    wire = json.dumps(links)
    for value in ("secret", "private", "8624", "Ravi", "Asha", "rice"):
        assert value not in wire
    assert shop == before


def test_confirmed_receipts_and_sales_add_aggregate_edges_and_undo_removes_them():
    shop = domain.start(True, DAY)
    command = dict(type="receive", item="milk", qty=2, supplier="ravi", paid=10)
    original = graph.subgraph(shop, ["milk"])
    transactions.execute(deepcopy(shop), command, DAY, True)
    assert graph.subgraph(shop, ["milk"]) == original
    transactions.execute(shop, command, DAY, True)
    shop["history"].append({"title": "Delivery", "undone": False})
    transaction = graph.subgraph(shop, ["milk"])["milk"]
    assert transaction["supplierDeliveries"] == transaction["supplierCreditDeliveries"] == 1
    transactions.execute(shop, dict(type="undo"), DAY, True)
    assert graph.subgraph(shop, ["milk"]) == original

    transactions.execute(shop, dict(command, paid=50), DAY, True)
    sale = dict(
        type="sale",
        items=[dict(item="milk", qty=1), dict(item="bread", qty=1)],
        customer="asha",
        paid=30,
    )
    transactions.execute(shop, sale, DAY, True)
    links = graph.subgraph(shop, ["milk", "bread", "rice"])
    assert links["milk"]["supplierDeliveries"] == 1
    assert "supplierCreditDeliveries" not in links["milk"]
    assert links["bread"]["creditBills"] == links["milk"]["creditBills"] == 1
    assert "creditBills" not in links["rice"]
    assert links["milk"]["soldUnits"] == 361
    assert all("relations" not in p for p in domain.view(shop, DAY)["products"])
