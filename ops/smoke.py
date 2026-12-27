"""Run inside a clean local Tinkili container. Never uses a live identity or AI."""

import os
import time

import httpx


def main():
    with httpx.Client(base_url=f"http://127.0.0.1:{os.getenv('PORT', '8080')}", timeout=8) as c:
        for n in range(40):
            try:
                if c.get("/api/health").json().get("ok"):
                    break
            except httpx.ConnectError:
                time.sleep(0.5)
        else:
            raise RuntimeError("The local server did not start.")
        config = c.get("/api/config").raise_for_status().json()
        languages = config.pop("spokenLanguages")
        assert config == {"mode": "local"}
        assert (
            isinstance(languages, list)
            and languages
            and all(isinstance(x, str) and x for x in languages)
        )
        assert "Tinkili" in c.get("/").text
        assert c.get("/manifest.webmanifest").json()["display"] == "standalone"
        assert c.get("/sw.js").status_code == 200
        for image in ("/pickup-stores.webp", "/pickup-groceries.webp"):
            assert c.get(image).raise_for_status().headers["content-type"] == "image/webp"
        assert c.get("/.env").status_code == 404
        before = c.get("/api/shop").raise_for_status().json()
        assert before["demo"] and not before["voice"]
        p = (
            c.post(
                "/api/plan",
                json={
                    "revision": 0,
                    "text": "Asha took 2 milk and 1 bread. ₹60 by UPI, rest on credit.",
                },
            )
            .raise_for_status()
            .json()
        )
        assert p["title"] == "Sale · ₹96"
        for _ in range(2):
            s = c.post("/api/confirm", json={"token": p["token"]}).raise_for_status().json()
            assert s["revision"] == 1 and s["reports"]["day"]["profit"] == 17
            assert s["accounts"][0]["balance"] == 176
        print("PASS · web shell, manifest, worker, private shop, split sale and retry")


if __name__ == "__main__":
    main()
