"""Opt-in paid integration checks against a fresh loopback session. No confirmations."""

import argparse
import json
from datetime import date, timedelta
from time import monotonic

import httpx


def run(port):
    tests = [
        ("green", "Add 10 kg of tomato extra in the stock.", "tomato", 10),
        (
            "lakshmi",
            "Can you add eggs to the stock, like 2 extra packets in the eggs, and with expiry 10 days from now?",
            "pack",
            None,
        ),
        ("lakshmi", "6 eggs per packet", "eggs", 12),
        ("lakshmi", "Can you add 2 extra bread B1 to the stock?", "bread", 2),
        ("lakshmi", "Today how many packets of milk we have sold?", "units", None),
        (
            "lakshmi",
            "നമ്മുടെ ഷോപ്പിൽ നിന്ന് ആരെങ്കിലും ക്രെഡിറ്റ് അല്ലെങ്കിൽ കടങ്ങൾ വാങ്ങിച്ചായിരുന്നോ?",
            "credit",
            None,
        ),
        ("lakshmi", "ഇന്ന് എന്തൊക്കെയുണ്ട് സ്റ്റോക്കിൽ? നമ്മൾ എന്താണ് റീഫിൽ ചെയ്യേണ്ടത്?", "inventory", None),
        (
            "lakshmi",
            "So milk packet pack B2 has 5 more stock has came today. Can you add it to the stock?",
            "milk",
            5,
        ),
        (
            "lakshmi",
            "New stock has came for the milk. Can we add it like 5 extra milk packets?",
            "milk",
            5,
        ),
        ("lakshmi", "A new stock has came, so you just list me the current stock.", "stock", None),
        ("lakshmi", "I have a new product to add", "name", None),
        ("lakshmi", "Make a bill for 2 milk and 1 bread", "sale", None),
        ("lakshmi", "Who owes me money?", "credit", None),
        ("lakshmi", "What are their names?", "names", None),
        ("lakshmi", "Take me to my incoming orders to accept one", "orders", None),
    ]
    failed = 0
    with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/", timeout=45) as c:
        assert c.get("config").json()["mode"] == "local"
        prev = {}
        for shop, text, expected, qty in tests:
            headers = {"x-tinkili-catalogue": shop}
            before = c.get("shop", headers=headers).raise_for_status().json()
            assert before["demo"] and before["voice"] and before["revision"] == 0
            body = dict(text=text, revision=0, lang="en-IN")
            if expected == "eggs" and prev.get("receipt"):
                body["receipt"] = prev["receipt"]
            if expected == "names" and prev.get("context"):
                body["context"] = prev["context"]
            start = monotonic()
            r = c.post("plan", headers=headers, json=body)
            result = r.json()
            elapsed = round(monotonic() - start, 3)
            action = result.get("action") or {}
            kind = result.get("kind")
            if qty:
                ok = (
                    kind == "review"
                    and action.get("type") == "receive"
                    and action.get("item") == expected
                    and action.get("qty") == qty
                )
                if expected == "eggs":
                    ok = (
                        ok
                        and "receipt" in body
                        and action.get("expiry")
                        == str(date.fromisoformat(before["today"]) + timedelta(days=10))
                    )
            elif expected == "sale":
                ok = (
                    kind == "review"
                    and action.get("type") == "sale"
                    and sorted((i["item"], i["qty"]) for i in action.get("items", []))
                    == [("bread", 1), ("milk", 2)]
                )
            elif expected == "pack":
                ok = (
                    kind == "guide"
                    and result.get("receipt")
                    and result.get("form")
                    and "token" not in result
                )
            elif expected == "name":
                ok = kind == "guide" and result.get("field") == "name"
            elif expected == "orders":
                ok = result.get("destination") == "orders"
            elif expected == "names":
                ok = kind == "answer" and "Asha" in str(result.get("lines"))
            elif expected == "units":
                ok = (
                    kind == "answer"
                    and (result.get("insight") or {}).get("item") == "milk"
                    and "0" in result["title"]
                )
            else:
                ok = kind == "answer" and (result.get("context") or {}).get("kind") == expected
            after = c.get("shop", headers=headers).raise_for_status().json()
            ok = bool(ok and r.is_success and before == after)
            failed += int(not ok)
            print(
                json.dumps(
                    dict(
                        passed=ok,
                        shop=shop,
                        utterance=text,
                        seconds=elapsed,
                        status=r.status_code,
                        kind=kind,
                        title=result.get("title"),
                        firstLine=result.get("lines", [None])[:1],
                        expected=expected,
                        action=action,
                        revision=after["revision"],
                    ),
                    ensure_ascii=False,
                ),
                flush=True,
            )
            prev = result
    print(json.dumps(dict(total=len(tests), passed=len(tests) - failed, failed=failed)))
    return int(failed > 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    raise SystemExit(run(parser.parse_args().port))
