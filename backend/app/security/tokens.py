"""Session tokens and the signed cookie that carries them.

The token is 32 random bytes. The database stores only its SHA-256 (column hashTokenSesion);
the cookie carries `<token>.<HMAC-SHA256(SESSION_SECRET, token)>`, so a tampered cookie is
rejected before any database lookup.
"""

import base64
import hashlib
import hmac
import secrets

COOKIE_NAME = "risqit_session"
COOKIE_PATH = "/api"


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _signature(secret: str, token: str) -> str:
    if not secret:
        raise RuntimeError("SESSION_SECRET no está configurado.")
    digest = hmac.new(secret.encode(), token.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def sign(secret: str, token: str) -> str:
    return f"{token}.{_signature(secret, token)}"


def unsign(secret: str, cookie_value: str | None) -> str | None:
    """Return the token if the signature is valid, else None."""
    if not cookie_value or cookie_value.count(".") != 1:
        return None
    token, signature = cookie_value.split(".")
    if not token or not hmac.compare_digest(signature, _signature(secret, token)):
        return None
    return token
