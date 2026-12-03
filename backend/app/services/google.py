""" "Continuar con Google": OpenID Connect with the authorization code flow (contract 3.2.0,
RF-AUT-05).

Offered only when GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are set. The flow:

1. `start`: a random `state`, `nonce` and PKCE verifier (S256 challenge) are kept in a signed,
   HttpOnly cookie that lives 10 minutes (SameSite=Lax, path /api/auth/google, because Google
   sends the browser back with a cross-site navigation); the browser goes to Google.
2. The callback checks `state` against that cookie, exchanges the code (with the verifier) at
   Google's token endpoint and validates the ID token with joserfc against Google's published
   keys: signature (RS256), issuer, audience (our client id), expiry, `nonce` and
   `email_verified`. Then:
   - an account already linked to that Google `sub` logs in (if it is active);
   - an account with the same email but not linked: nothing happens until the person logs in
     once with that account's password, in the same browser (the verified identity waits in a
     signed cookie for 15 minutes); then they are linked (`vinculacion_google`);
   - nobody: a new account, following `registro_usuarios`, once the person answers "¿Para qué
     vas a usar la plataforma?" (the identity waits in the same kind of cookie).

`exchange_code` and `fetch_jwks` are the only calls to Google; the tests replace them.
"""

import hmac
import time
from dataclasses import dataclass

import httpx
from authlib.common.security import generate_token
from authlib.common.urls import add_params_to_uri
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from fastapi import Request
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet
from joserfc.jwt import JWTClaimsRegistry
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.enums import EventType
from app.db.models import User
from app.security import sealed
from app.services import audit, emailaddr

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
SCOPE = "openid email profile"
CALLBACK_PATH = "/api/auth/google/callback"

FLOW = "google-flow"
IDENTITY = "google-identity"
FLOW_COOKIE = "risqit_google_flow"
FLOW_COOKIE_PATH = "/api/auth/google"
IDENTITY_COOKIE = "risqit_google_identity"
IDENTITY_COOKIE_PATH = "/api/auth"
FLOW_TTL = 600
IDENTITY_TTL = 900
JWKS_TTL = 3600
HTTP_TIMEOUT = 10.0

LINK = "vincular"
SIGNUP = "registro"


class GoogleError(Exception):
    """The Google login did not go through; `code` goes to the login screen (?google=code)."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


@dataclass(frozen=True)
class Identity:
    subject: str
    email: str
    name: str | None
    # Contract 4.0.0: the profile's given_name / family_name claims (scope "profile"); they
    # prefill the sign-up form, where they can be edited.
    given_name: str | None = None
    family_name: str | None = None


# --- the flow ---------------------------------------------------------------------------------


def redirect_origin(request: Request) -> str:
    """The origin the browser is using, if it is one of PUBLIC_ORIGIN (each must be registered
    as an authorized redirect URI at Google); otherwise the first one."""
    allowed = get_settings().allowed_origins
    host = (request.headers.get("host") or "").lower()
    candidate = f"https://{host.removesuffix(':443')}"
    return candidate if candidate in allowed else allowed[0]


def start(request: Request) -> tuple[str, str]:
    """(URL at Google, flow cookie value)."""
    settings = get_settings()
    state, nonce, verifier = generate_token(32), generate_token(32), generate_token(64)
    redirect_uri = redirect_origin(request) + CALLBACK_PATH
    url = add_params_to_uri(
        AUTH_URL,
        [
            ("response_type", "code"),
            ("client_id", settings.google_client_id),
            ("redirect_uri", redirect_uri),
            ("scope", SCOPE),
            ("state", state),
            ("nonce", nonce),
            ("code_challenge", create_s256_code_challenge(verifier)),
            ("code_challenge_method", "S256"),
            ("prompt", "select_account"),
        ],
    )
    cookie = sealed.seal(
        FLOW,
        {"state": state, "nonce": nonce, "verifier": verifier, "redirect_uri": redirect_uri},
        FLOW_TTL,
    )
    return url, cookie


def finish(flow_cookie: str | None, state: str | None, code: str | None) -> Identity:
    """Check `state`, exchange the code and validate the ID token. Raises GoogleError."""
    flow = sealed.unseal(FLOW, flow_cookie)
    if flow is None or not state or not hmac.compare_digest(str(flow["state"]), state):
        raise GoogleError("error", "estado_invalido")
    if not code:
        raise GoogleError("error", "sin_codigo")
    tokens = exchange_code(code, flow["verifier"], flow["redirect_uri"])
    id_token = tokens.get("id_token") if isinstance(tokens, dict) else None
    if not isinstance(id_token, str):
        raise GoogleError("error", "sin_id_token")
    return verify_id_token(id_token, flow["nonce"])


def verify_id_token(id_token: str, nonce: str) -> Identity:
    settings = get_settings()
    try:
        keys = KeySet.import_key_set(fetch_jwks())
        token = jwt.decode(id_token, keys, algorithms=["RS256"])
        JWTClaimsRegistry(
            leeway=60,
            iss={"essential": True, "values": list(ISSUERS)},
            aud={"essential": True, "value": settings.google_client_id},
            exp={"essential": True},
            sub={"essential": True},
            nonce={"essential": True, "value": nonce},
        ).validate(token.claims)
    except (JoseError, ValueError, KeyError, TypeError) as exc:
        raise GoogleError("error", f"id_token_invalido:{type(exc).__name__}") from None
    claims = token.claims
    if claims.get("email_verified") is not True:
        raise GoogleError("correo_no_verificado", "correo_no_verificado")
    subject = claims.get("sub")
    if not isinstance(subject, str) or not 1 <= len(subject) <= 255:
        raise GoogleError("error", "sub_invalido")
    try:
        email = emailaddr.normalize(claims.get("email"))
    except emailaddr.EmailError:
        email = None
    if email is None:
        raise GoogleError("correo_no_verificado", "sin_correo")

    def text(claim: str) -> str | None:
        value = claims.get(claim)
        return " ".join(value.split())[:100] or None if isinstance(value, str) else None

    return Identity(
        subject, email, text("name"), given_name=text("given_name"), family_name=text("family_name")
    )


# --- calls to Google (replaced in the tests) ----------------------------------------------------


def exchange_code(code: str, verifier: str, redirect_uri: str) -> dict:
    settings = get_settings()
    try:
        response = httpx.post(
            TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "code_verifier": verifier,
            },
            headers={"Accept": "application/json"},
            timeout=HTTP_TIMEOUT,
        )
    except httpx.HTTPError:
        raise GoogleError("error", "token_endpoint_inaccesible") from None
    if response.status_code != 200:
        raise GoogleError("error", f"token_endpoint_{response.status_code}")
    return response.json()


_jwks: tuple[float, dict] | None = None


def fetch_jwks() -> dict:
    """Google's signing keys, cached for an hour."""
    global _jwks
    if _jwks is not None and time.monotonic() - _jwks[0] < JWKS_TTL:
        return _jwks[1]
    try:
        response = httpx.get(JWKS_URL, timeout=HTTP_TIMEOUT)
        response.raise_for_status()
        keys = response.json()
    except (httpx.HTTPError, ValueError):
        raise GoogleError("error", "jwks_inaccesible") from None
    _jwks = (time.monotonic(), keys)
    return keys


# --- the identity waiting for the password (link) or for the reason (signup) -------------------


def identity_cookie(identity: Identity, purpose: str) -> str:
    return sealed.seal(
        IDENTITY,
        {
            "sub": identity.subject,
            "email": identity.email,
            "name": identity.name,
            "given": identity.given_name,
            "family": identity.family_name,
            "p": purpose,
        },
        IDENTITY_TTL,
    )


def waiting_identity(request: Request, purpose: str | None = None) -> tuple[Identity, str] | None:
    data = sealed.unseal(IDENTITY, request.cookies.get(IDENTITY_COOKIE))
    if data is None or (purpose is not None and data.get("p") != purpose):
        return None
    try:
        identity = Identity(
            str(data["sub"]),
            str(data["email"]),
            data.get("name"),
            given_name=data.get("given"),
            family_name=data.get("family"),
        )
        return identity, str(data["p"])
    except KeyError:
        return None


def user_for(db: Session, identity: Identity) -> tuple[User | None, User | None]:
    """(account linked to this Google subject, account with the same email)."""
    linked = db.execute(
        select(User).where(User.google_subject == identity.subject).with_for_update()
    ).scalar_one_or_none()
    by_email = (
        None
        if linked is not None
        else db.execute(select(User).where(User.email == identity.email)).scalar_one_or_none()
    )
    return linked, by_email


def link(db: Session, user: User, identity: Identity, request: Request) -> bool:
    """Link after a password login in the browser that holds the verified identity: only if the
    emails match and neither side is linked yet. The caller commits."""
    if user.google_subject is not None or user.email != identity.email:
        return False
    taken = db.execute(select(User.id).where(User.google_subject == identity.subject)).first()
    if taken:
        return False
    user.google_subject = identity.subject
    audit.record(
        db,
        EventType.GOOGLE_LINKED,
        user_id=user.id,
        request=request,
        detail={"idUsuario": user.id, "correo": identity.email},
    )
    return True
