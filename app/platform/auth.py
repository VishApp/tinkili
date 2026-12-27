import os
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import sha256
from ipaddress import ip_address

from fastapi import HTTPException, Request, Response

from app.platform import activity, owners, throttle
from app.platform.store import DEMO_LIFETIME, local_store
from app.shop.locations import STORES

COOKIE = "tinkili_session"


@dataclass(frozen=True)
class Principal:
    uid: str
    shop_id: str
    demo: bool
    role: str
    ip: str
    store_key: str = "lakshmi"


def _required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required in cloud mode.")
    return value


def config() -> dict:
    mode = os.environ.get("TINKILI_MODE", "local")
    if mode == "local" and "K_SERVICE" not in os.environ:
        return {"mode": "local"}
    if mode != "cloud":
        raise RuntimeError("Use TINKILI_MODE=cloud on Cloud Run or local on loopback.")
    if any(
        os.environ.get(key) for key in ("FIREBASE_AUTH_EMULATOR_HOST", "FIRESTORE_EMULATOR_HOST")
    ):
        raise RuntimeError("Emulators cannot be used by the cloud service.")
    project = _required("GOOGLE_CLOUD_PROJECT")
    return {
        "mode": "cloud",
        "firebase": {
            "projectId": project,
            "apiKey": _required("FIREBASE_API_KEY"),
            "appId": _required("FIREBASE_APP_ID"),
            "authDomain": os.environ.get("FIREBASE_AUTH_DOMAIN") or f"{project}.firebaseapp.com",
        },
        "ownerEnabled": bool(owners.allowlist(os.environ.get("TINKILI_OWNER_EMAILS", ""))),
        "appCheckKey": _required("FIREBASE_APP_CHECK_KEY"),
    }


@lru_cache
def _firebase(project):
    import firebase_admin

    return firebase_admin.initialize_app(
        options={"projectId": project, "httpTimeout": 10}, name=f"tinkili-{project}"
    )


def validate_config() -> None:
    settings = config()
    if settings["mode"] == "cloud":
        _firebase(settings["firebase"]["projectId"])


def _local(request, response):
    host = request.url.hostname
    peer = request.client.host if request.client else ""
    if not (
        (host in ("localhost", "127.0.0.1", "::1") and peer in ("127.0.0.1", "::1", "testclient"))
        or (host == "testserver" and peer == "testclient")
    ):
        raise HTTPException(403, "Local mode is only available on this computer.")
    origin = request.headers.get("origin")
    if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(403, "Open Tinkili directly on this computer.")
    uid, token = local_store().session(request.cookies.get(COOKIE))
    if token:
        response.set_cookie(
            COOKIE,
            token,
            max_age=int(DEMO_LIFETIME.total_seconds()),
            secure=request.url.scheme == "https",
            httponly=True,
            samesite="strict",
        )
    return Principal(uid, f"demo-{uid}", True, "judge", peer)


def _ip(request):
    if "K_SERVICE" in os.environ:
        # Direct Cloud Run ingress. Ignore any client-supplied prefix.
        forwarded = request.headers.getlist("x-forwarded-for")
        value = forwarded[-1].rsplit(",", 1)[-1].strip() if forwarded else ""
    else:
        value = request.client.host if request.client else ""
    try:
        address = ip_address(value)
        return str(getattr(address, "ipv4_mapped", None) or address)
    except ValueError:
        return "unknown"


def _principal(claims, ip):
    uid = claims.get("uid")
    provider = claims.get("firebase", {}).get("sign_in_provider")
    if not isinstance(uid, str) or not uid or claims.get("firebase", {}).get("tenant"):
        raise HTTPException(403, "This account cannot access Tinkili.")
    key = sha256(uid.encode()).hexdigest()
    if provider == "anonymous":
        return Principal(uid, f"demo-{key}", True, "judge", ip)
    allowed = owners.allowlist(os.environ.get("TINKILI_OWNER_EMAILS", ""))
    if (
        provider == "google.com"
        and claims.get("email_verified") is True
        and isinstance(claims.get("email"), str)
        and claims["email"].casefold() in allowed
    ):
        return Principal(uid, f"owner-{key}", False, "owner", ip)
    raise HTTPException(403, "This account cannot access Tinkili.")


def _identify(request: Request, response: Response) -> Principal:
    settings = config()
    if settings["mode"] == "local":
        return _local(request, response)

    # Cloud Run may intercept Authorization before Firebase receives the request.
    bearer = request.headers.get("x-tinkili-identity", request.headers.get("authorization", ""))
    method, _, token = bearer.partition(" ")
    if method.lower() != "bearer" or not token.strip():
        raise HTTPException(401, "Sign in to continue.")
    check = request.headers.get("x-firebase-appcheck")
    if not check:
        raise HTTPException(403, "App verification is required.")

    from firebase_admin import app_check, auth
    from firebase_admin.exceptions import FirebaseError
    from google.auth.exceptions import GoogleAuthError
    from jwt.exceptions import PyJWTError
    from requests.exceptions import RequestException

    app = _firebase(settings["firebase"]["projectId"])
    try:
        attestation = app_check.verify_token(check, app=app)
    except (ValueError, PyJWTError):
        raise HTTPException(403, "App verification failed.") from None
    except (FirebaseError, GoogleAuthError, RequestException):
        raise HTTPException(503, "App verification is temporarily unavailable.") from None
    if attestation.get("sub") != settings["firebase"]["appId"]:
        raise HTTPException(403, "App verification failed.")
    try:
        claims = auth.verify_id_token(token, app=app, check_revoked=True)
    except (
        ValueError,
        PyJWTError,
        auth.InvalidIdTokenError,
        auth.UserDisabledError,
        auth.UserNotFoundError,
    ):
        raise HTTPException(401, "Sign in again to continue.") from None
    except (FirebaseError, GoogleAuthError, RequestException):
        raise HTTPException(503, "Sign-in verification is temporarily unavailable.") from None
    return _principal(claims, _ip(request))


def pickup_merchant(user):
    if user.demo:
        return user.role == "judge" and user.shop_id.startswith("demo-")
    return user.role == "owner" and user.shop_id == "owner-" + sha256(user.uid.encode()).hexdigest()


def branch(user, key):
    if key not in STORES or not user.demo or user.role != "judge" or user.store_key != "lakshmi":
        raise HTTPException(403, "Choose a store from the list.")
    if key == "lakshmi":
        return user
    digest = sha256(f"{user.shop_id}|{key}".encode()).hexdigest()
    return replace(user, shop_id="demo-" + digest, store_key=key)


def identify(request: Request, response: Response) -> Principal:
    user = _scoped(request, response)
    if user.role != "shopper":
        activity.identify(user.shop_id)
    throttle.enforce(request, user)
    return user


def _scoped(request: Request, response: Response) -> Principal:
    user = _identify(request, response)
    if any(len(request.headers.getlist(k)) > 1 for k in ("x-tinkili-shop", "x-tinkili-catalogue")):
        raise HTTPException(403, "Open a single store at a time.")
    target = request.headers.get("x-tinkili-shop")
    key = request.headers.get("x-tinkili-catalogue")
    if target is None:
        return branch(user, key) if key is not None else user
    if key is not None:
        raise HTTPException(403, "Open a single store at a time.")
    if (
        not user.demo
        or user.role != "judge"
        or not re.fullmatch(r"(?:demo|owner)-[a-f0-9]{64}", target)
        or target == user.shop_id
    ):
        raise HTTPException(403, "Open a valid customer link.")
    return Principal(user.uid, target, target.startswith("demo-"), "shopper", user.ip)
