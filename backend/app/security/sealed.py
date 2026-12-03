"""Short-lived signed values for cookies (contract 3.2.0, "Continuar con Google").

`seal(purpose, data, ttl)` returns `<base64url(JSON)>.<HMAC-SHA256>`; the HMAC key is derived
from SESSION_SECRET and the purpose, so a value issued for one purpose (the OIDC flow, the
Google identity waiting for the "¿Para qué…?" text or for the password that links it) is never
accepted for another. The values are signed, not encrypted: they only hold what the browser
that carries them already knows (its own Google identity, the PKCE verifier and nonce it sent).
"""

import base64
import hashlib
import hmac
import json
import time

from app.config import get_settings


def _key(purpose: str) -> bytes:
    secret = get_settings().session_secret
    if not secret:
        raise RuntimeError("SESSION_SECRET no está configurado.")
    return hmac.new(secret.encode(), f"risqit-sealed:{purpose}".encode(), hashlib.sha256).digest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def seal(purpose: str, data: dict, ttl_seconds: int) -> str:
    body = _b64(json.dumps({**data, "_exp": int(time.time()) + ttl_seconds}).encode())
    mac = _b64(hmac.new(_key(purpose), body.encode(), hashlib.sha256).digest())
    return f"{body}.{mac}"


def unseal(purpose: str, value: str | None) -> dict | None:
    """The data if the signature is valid and it has not expired, else None."""
    if not value or value.count(".") != 1:
        return None
    body, mac = value.split(".")
    expected = _b64(hmac.new(_key(purpose), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(mac, expected):
        return None
    try:
        data = json.loads(_unb64(body))
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("_exp"), int):
        return None
    if data.pop("_exp") < time.time():
        return None
    return data
