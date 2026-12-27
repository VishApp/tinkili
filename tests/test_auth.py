import json
import time
from datetime import timedelta
from typing import Annotated

import jwt
import pytest
import requests
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from firebase_admin import credentials
from google.auth.credentials import AnonymousCredentials

from app.platform import auth, store


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for name in (
        "K_SERVICE",
        "FIREBASE_AUTH_EMULATOR_HOST",
        "FIRESTORE_EMULATOR_HOST",
        "FIREBASE_AUTH_DOMAIN",
        "TINKILI_OWNER_EMAILS",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TINKILI_MODE", "local")
    monkeypatch.setenv("TINKILI_DB", str(tmp_path / "test.db"))


@pytest.fixture
def api():
    app = FastAPI()

    @app.get("/who")
    def who(person: Annotated[auth.Principal, Depends(auth.identify)]):
        return person

    return app


@pytest.fixture
def cloud(monkeypatch):
    values = {
        "K_SERVICE": "tinkili",
        "TINKILI_MODE": "cloud",
        "GOOGLE_CLOUD_PROJECT": "demo-tinkili",
        "FIREBASE_API_KEY": "public-browser-key",
        "FIREBASE_APP_ID": "1:123:web:test",
        "FIREBASE_APP_CHECK_KEY": "public-site-key",
        "TINKILI_OWNER_EMAILS": "shop@example.com, Second@example.com",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    return values


def test_local_cookie_restart_isolation_and_expiry(api, monkeypatch):
    assert auth.config() == {"mode": "local"}
    auth.validate_config()
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    a = TestClient(api, base_url="https://localhost")
    b = TestClient(api, base_url="http://127.0.0.1")
    response = a.get("/who")
    one = response.json()
    assert one["role"] == "judge" and one["demo"] is True
    cookie = response.headers["set-cookie"].lower()
    for flag in ("httponly", "samesite=strict", "secure", "max-age=86400"):
        assert flag in cookie
    assert a.cookies[auth.COOKIE] not in response.text
    store._open_local.cache_clear()
    assert a.get("/who").json() == one
    b.cookies.set(auth.COOKIE, "a" * 43)
    second = b.get("/who")
    assert second.json()["shop_id"] != one["shop_id"]
    assert second.cookies[auth.COOKIE] != "a" * 43
    assert a.get("/who", headers={"origin": "https://other.test"}).status_code == 403
    assert a.get("/who", headers={"host": "other.test"}).status_code == 403
    now += timedelta(days=1)
    assert a.get("/who").json()["uid"] != one["uid"]


def test_cloud_run_never_falls_back_to_local(monkeypatch):
    monkeypatch.setenv("K_SERVICE", "tinkili")
    for setting in (None, "local", "cloud-typo"):
        if setting is None:
            monkeypatch.delenv("TINKILI_MODE", raising=False)
        else:
            monkeypatch.setenv("TINKILI_MODE", setting)
        with pytest.raises(RuntimeError):
            auth.validate_config()
        with pytest.raises(RuntimeError):
            store.make_store()


def test_cloud_config_is_public_and_requires_app_check(monkeypatch, cloud):
    config = auth.config()
    assert config["firebase"]["authDomain"] == "demo-tinkili.firebaseapp.com"
    assert "shop@example.com" not in str(config)
    assert config["ownerEnabled"] is True
    monkeypatch.delenv("TINKILI_OWNER_EMAILS")
    assert auth.config()["ownerEnabled"] is False
    for key in ("FIREBASE_AUTH_EMULATOR_HOST", "FIRESTORE_EMULATOR_HOST"):
        with monkeypatch.context() as env:
            env.setenv(key, "127.0.0.1:9999")
            with pytest.raises(RuntimeError):
                auth.validate_config()
    monkeypatch.delenv("FIREBASE_APP_CHECK_KEY")
    with pytest.raises(RuntimeError):
        auth.validate_config()


def test_provider_and_verified_allowlist_are_both_required(monkeypatch, cloud):
    claims = {
        "uid": "user-123",
        "email_verified": True,
        "email": "second@example.com",
        "firebase": {"sign_in_provider": "google.com"},
    }
    owner = auth._principal(claims, "ip")
    assert owner.role == "owner" and owner.demo is False
    guest = auth._principal(
        {**claims, "firebase": {"sign_in_provider": "anonymous"}}, "ip"
    )
    assert guest.shop_id != owner.shop_id and guest.demo
    for changes in (
        {"email_verified": False},
        {"email": "unlisted@example.com"},
        {"firebase": {"sign_in_provider": "password"}},
        {"firebase": {"sign_in_provider": "anonymous", "tenant": "other"}},
    ):
        with pytest.raises(auth.HTTPException) as caught:
            auth._principal({**claims, **changes}, "ip")
        assert caught.value.status_code == 403
    monkeypatch.delenv("TINKILI_OWNER_EMAILS")
    with pytest.raises(auth.HTTPException):
        auth._principal(claims, "ip")


def test_firebase_admin_offline_verification_and_revocation(api, cloud, monkeypatch):
    # Supply synthetic public keys and account records at the SDK's network boundary.
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
    keys = {"keys": [{**public, "alg": "RS256", "kid": "sample", "use": "sig"}]}
    user = {"localId": "judge-1", "validSince": "0"}

    def request(session, method, url, **kwargs):
        if url.endswith("/accounts:lookup"):
            data = {"users": [user]}
        elif "metadata/x509/" in url:
            data = keys
        else:
            pytest.fail("Unexpected outgoing request")
        result = requests.Response()
        result.status_code = 200
        result._content = json.dumps(data).encode()
        return result

    monkeypatch.setattr(
        credentials.ApplicationDefault,
        "get_credential",
        lambda self: AnonymousCredentials(),
    )
    monkeypatch.setattr(requests.Session, "request", request)
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: keys)
    now = int(time.time())

    def sign(payload):
        return jwt.encode(
            {"iat": now, "exp": now + 120, **payload},
            private,
            algorithm="RS256",
            headers={"kid": "sample"},
        )

    identity = {
        "iss": "https://securetoken.google.com/demo-tinkili",
        "aud": "demo-tinkili",
        "sub": "judge-1",
        "firebase": {"sign_in_provider": "anonymous"},
    }
    check = {
        "iss": "https://firebaseappcheck.googleapis.com/123",
        "aud": ["projects/demo-tinkili"],
        "sub": cloud["FIREBASE_APP_ID"],
    }
    client = TestClient(api)
    bearer = {"Authorization": "Bearer " + sign(identity)}
    headers = {**bearer, "X-Firebase-AppCheck": sign(check)}
    assert client.get("/who").status_code == 401
    assert client.get("/who", headers=bearer).status_code == 403
    assert (
        client.get(
            "/who", headers={**headers, "X-Firebase-AppCheck": "invalid"}
        ).status_code
        == 403
    )
    for invalid in (
        {"sub": "wrong-app"},
        {"exp": now - 5},
        {"aud": ["projects/other"]},
    ):
        bad = {**headers, "X-Firebase-AppCheck": sign({**check, **invalid})}
        assert client.get("/who", headers=bad).status_code == 403
    for invalid in ({"aud": "other"}, {"exp": now - 5}):
        bad = {**headers, "Authorization": "Bearer " + sign({**identity, **invalid})}
        assert client.get("/who", headers=bad).status_code == 401
    session = client.get(
        "/who",
        headers={**headers, "X-Forwarded-For": "spoofed, 192.0.2.1", "X-Shop": "other"},
    )
    assert session.status_code == 200, session.text
    assert session.json()["role"] == "judge"
    assert session.json()["shop_id"].startswith("demo-")
    assert session.json()["ip"] == "192.0.2.1"
    forwarded = {"X-Tinkili-Identity": bearer["Authorization"], "X-Firebase-AppCheck": sign(check)}
    assert client.get("/who", headers=forwarded).json()["shop_id"] == session.json()["shop_id"]
    assert client.get("/who", headers={"X-Tinkili-Identity": bearer["Authorization"]}).status_code == 403
    assert client.get("/who", headers={**forwarded, "X-Tinkili-Identity": "invalid"}).status_code == 401
    user["validSince"] = str(now + 10)
    assert client.get("/who", headers=forwarded).status_code == 401
    assert client.get("/who", headers=headers).status_code == 401


def test_invalid_owner_configuration_never_enables_access(monkeypatch, cloud):
    monkeypatch.setenv("TINKILI_OWNER_EMAILS", "*@example.org,not-an-address")
    with pytest.raises(RuntimeError, match="Invalid TINKILI_OWNER_EMAILS"):
        auth.config()


def test_configured_counter_survives_new_sessions_without_exposing_a_second_owner(monkeypatch):
    from app import main

    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.setenv("TINKILI_OWNER_EMAILS", "a@example.org,b@example.org")
    claims = dict(uid="first", email="a@example.org", email_verified=True,
                  firebase={"sign_in_provider": "google.com"})
    now = store._now()
    monkeypatch.setattr(store, "_now", lambda: now)
    monkeypatch.setattr(auth, "_identify", lambda *_: auth._principal(claims, "127.0.0.1"))
    with TestClient(main.app) as client:
        shop = client.get("/api/shop").raise_for_status().json()
        assert not shop["demo"] and not shop["products"]
        draft = client.post("/api/plan", json={"revision": 0, "action": {
            "type": "product", "name": "Juniper Sachet", "qty": 17, "price": 43,
        }}).raise_for_status().json()
        assert draft["kind"] == "review"
        assert client.get("/api/shop").json()["products"] == []
        client.post("/api/confirm", json={"token": draft["token"]}).raise_for_status()
    store._open_local.cache_clear()
    now += timedelta(days=31)
    with TestClient(main.app) as fresh:
        retained = fresh.get("/api/shop").raise_for_status().json()
        assert retained["shopId"] == shop["shopId"]
        assert retained["products"][0]["qty"] == 17
        claims.update(uid="second", email="b@example.org")
        second = fresh.get("/api/shop").raise_for_status().json()
        assert second["shopId"] != shop["shopId"] and not second["products"]
        assert fresh.get("/api/shop", headers={"X-Tinkili-Shop": shop["shopId"]}).status_code == 403
