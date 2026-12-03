"""Contract 3.2.0 (RF-AUT-05): "Continuar con Google" against a mocked provider.

Google is replaced by a synthetic RSA key: `exchange_code` returns an ID token signed with it
and `fetch_jwks` publishes its public half, so the real validation (signature, issuer,
audience, expiry, nonce, email_verified), state and PKCE checks run unchanged. Identities,
addresses and users are synthetic; nothing reaches Google."""

import time
from urllib.parse import parse_qs, urlsplit

import pytest
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from joserfc import jwt
from joserfc.jwk import RSAKey
from sqlalchemy import select, update

from app.config import get_settings
from app.db.enums import EventType, UserState
from app.db.models import User
from app.services import google
from tests.conftest import ORIGIN, PASSWORD, logged_in, login, make_user, new_client
from tests.test_recovery_mail import events, synthetic_address
from tests.test_registration import REASON, set_mode

CLIENT_ID = "synthetic-client-id.apps.googleusercontent.com"
KEY = RSAKey.generate_key(2048, parameters={"kid": "synthetic-1"}, private=True)
OTHER_KEY = RSAKey.generate_key(2048, parameters={"kid": "synthetic-1"}, private=True)


class FakeGoogle:
    """Token endpoint and JWKS of a synthetic provider."""

    def __init__(self) -> None:
        self.claims: dict = {}
        self.key = KEY
        self.exchanges: list[tuple[str, str, str]] = []

    def exchange_code(self, code: str, verifier: str, redirect_uri: str) -> dict:
        self.exchanges.append((code, verifier, redirect_uri))
        token = jwt.encode({"alg": "RS256", "kid": "synthetic-1"}, self.claims, self.key)
        return {"access_token": "synthetic", "id_token": token, "token_type": "Bearer"}

    @staticmethod
    def fetch_jwks() -> dict:
        return {"keys": [KEY.as_dict(private=False)]}


@pytest.fixture
def fake(db_url, monkeypatch) -> FakeGoogle:
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "synthetic-client-secret")
    get_settings.cache_clear()
    provider = FakeGoogle()
    monkeypatch.setattr(google, "exchange_code", provider.exchange_code)
    monkeypatch.setattr(google, "fetch_jwks", provider.fetch_jwks)
    yield provider
    get_settings.cache_clear()


# The sign-up form (contract 4.0.0): the names come prefilled from Google and can be edited.
SIGNUP = {"reason": REASON, "given_names": "Persona", "surnames": "Sintética"}


def start(client) -> dict[str, str]:
    r = client.get("/api/auth/google/start", follow_redirects=False)
    assert r.status_code == 302, r.text
    url = urlsplit(r.headers["location"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == google.AUTH_URL
    return {k: v[0] for k, v in parse_qs(url.query).items()}


def claims_for(params: dict, sub: str, email: str, **overrides) -> dict:
    now = int(time.time())
    return {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "sub": sub,
        "email": email,
        "email_verified": True,
        "name": "Persona Sintética",
        "given_name": "Persona",
        "family_name": "Sintética",
        "nonce": params["nonce"],
        "iat": now,
        "exp": now + 300,
        **overrides,
    }


def google_login(client, fake: FakeGoogle, sub: str, email: str, **overrides):
    params = start(client)
    fake.claims = claims_for(params, sub, email, **overrides)
    return client.get(
        "/api/auth/google/callback",
        params={"code": "synthetic-code", "state": params["state"]},
        follow_redirects=False,
    )


def location(r) -> str:
    assert r.status_code == 303, r.text
    return r.headers["location"]


def get_user(db, **where) -> User:
    db.expire_all()
    column, value = next(iter(where.items()))
    return db.execute(select(User).where(getattr(User, column) == value)).scalar_one()


# --- configuration ----------------------------------------------------------------------------


def test_disabled_without_both_variables(client, db):
    assert client.get("/api/auth/registration").json() == {
        "mode": "con_aprobacion",
        "google": False,
    }
    for path in ("start", "callback", "pending"):
        assert client.get(f"/api/auth/google/{path}", follow_redirects=False).status_code == 404
    assert client.post("/api/auth/google/register", json=SIGNUP).status_code == 404


def test_start_uses_pkce_state_and_nonce_in_a_signed_cookie(client, fake):
    assert client.get("/api/auth/registration").json()["google"] is True
    r = client.get("/api/auth/google/start", follow_redirects=False)
    params = {k: v[0] for k, v in parse_qs(urlsplit(r.headers["location"]).query).items()}
    assert params["client_id"] == CLIENT_ID
    assert params["redirect_uri"] == f"{ORIGIN}/api/auth/google/callback"
    assert params["response_type"] == "code" and params["scope"] == "openid email profile"
    assert params["code_challenge_method"] == "S256"
    assert len(params["state"]) >= 32 and len(params["nonce"]) >= 32
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{google.FLOW_COOKIE}=")
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/api/auth/google"):
        assert attribute.lower() in cookie.lower()
    assert "client-secret" not in r.headers["location"]
    # the callback sends the verifier whose S256 challenge went to Google
    fake.claims = claims_for(params, "sub-pkce", synthetic_address())
    client.get(
        "/api/auth/google/callback",
        params={"code": "c", "state": params["state"]},
        follow_redirects=False,
    )
    [(_, verifier, redirect_uri)] = fake.exchanges
    assert create_s256_code_challenge(verifier) == params["code_challenge"]
    assert redirect_uri == params["redirect_uri"]


# --- validation ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "code", "reason"),
    [
        ({"aud": "otro-cliente.apps.googleusercontent.com"}, "error", "id_token_invalido"),
        ({"iss": "https://accounts.example.test"}, "error", "id_token_invalido"),
        ({"exp": int(time.time()) - 3600}, "error", "id_token_invalido"),
        ({"nonce": "otro-nonce-sintetico"}, "error", "id_token_invalido"),
        ({"email_verified": False}, "correo_no_verificado", "correo_no_verificado"),
        ({"email_verified": "true"}, "correo_no_verificado", "correo_no_verificado"),
    ],
)
def test_invalid_id_tokens_never_log_in(client, fake, db, overrides, code, reason):
    r = google_login(client, fake, "sub-invalid", synthetic_address(), **overrides)
    assert location(r) == f"/login?google={code}"
    assert "risqit_session" not in r.headers.get("set-cookie", "")
    assert client.get("/api/auth/me").status_code == 401
    [event] = events(db, EventType.LOGIN_FAILED)
    assert event.detail["metodo"] == "google" and event.detail["motivo"].startswith(reason)
    assert db.execute(select(User.id).where(User.google_subject == "sub-invalid")).first() is None


def test_signature_state_and_cancel_are_checked(client, fake, db):
    fake.key = OTHER_KEY  # signed by a key Google did not publish (same kid)
    assert location(google_login(client, fake, "s", synthetic_address())) == "/login?google=error"
    fake.key = KEY
    params = start(client)
    fake.claims = claims_for(params, "s", synthetic_address())
    wrong_state = client.get(
        "/api/auth/google/callback",
        params={"code": "c", "state": "estado-ajeno"},
        follow_redirects=False,
    )
    assert location(wrong_state) == "/login?google=error"
    # a callback without the flow cookie (another browser) is refused too
    stranger = new_client()
    r = stranger.get(
        "/api/auth/google/callback",
        params={"code": "c", "state": params["state"]},
        follow_redirects=False,
    )
    assert location(r) == "/login?google=error"
    cancel = client.get(
        "/api/auth/google/callback", params={"error": "access_denied"}, follow_redirects=False
    )
    assert location(cancel) == "/login?google=cancelado"
    reasons = [e.detail["motivo"] for e in events(db, EventType.LOGIN_FAILED)]
    assert reasons[0].startswith("id_token_invalido")
    assert reasons[1:] == ["estado_invalido", "estado_invalido", "google_access_denied"]


# --- new accounts follow registro_usuarios ------------------------------------------------------


def test_with_approval_google_account_is_pending_until_approved(client, fake, db):
    address = synthetic_address()
    r = google_login(client, fake, "sub-ana", address)
    assert location(r) == "/registro/google"
    waiting = client.get("/api/auth/google/pending")
    assert waiting.json() == {
        "purpose": "registro",
        "email": address,
        "given_names": "Persona",
        "surnames": "Sintética",
    }
    assert (
        client.post("/api/auth/google/register", json={**SIGNUP, "reason": " "}).status_code == 422
    )
    created = client.post("/api/auth/google/register", json=SIGNUP)
    assert created.status_code == 201 and created.json()["state"] == "pendiente"
    assert client.get("/api/auth/google/pending").status_code == 404  # consumed
    account = get_user(db, google_subject="sub-ana")
    assert account.state == UserState.PENDING and not account.active
    assert account.password_hash is None and not account.must_change_password
    assert account.email == address and account.username == "sinteticap"  # same rule as the form
    assert account.full_name == "Persona Sintética" and account.registration_reason == REASON
    invalid, event = events(db, EventType.REGISTRATION_REQUESTED)  # the blank reason too
    assert invalid.detail["motivo"] == "datos_invalidos" and invalid.detail["metodo"] == "google"
    assert event.detail["metodo"] == "google" and event.detail["estado"] == "pendiente"

    assert location(google_login(client, fake, "sub-ana", address)) == "/login?google=pendiente"
    admin = logged_in(db, "synthetic-admin")
    assert admin.post(f"/api/users/{account.id}/approve", json={}).status_code == 200
    listed = {u["username"]: u for u in admin.get("/api/users").json()}[account.username]
    assert listed["google"] is True and listed["has_password"] is False

    r = google_login(client, fake, "sub-ana", address)
    assert location(r) == "/"
    me = client.get("/api/auth/me").json()
    assert me["username"] == account.username
    assert me["google"] is True and me["has_password"] is False
    assert me["tour_completed"] is False
    [login_event] = events(db, EventType.GOOGLE_LOGIN)
    assert login_event.user_id == account.id


def test_open_mode_creates_an_active_account_and_logs_in(client, fake, db):
    set_mode(db, "abierto")
    address = synthetic_address()
    assert location(google_login(client, fake, "sub-beto", address)) == "/registro/google"
    edited = {**SIGNUP, "given_names": " Beto  Ramón ", "surnames": "Núñez de la Sierra"}
    r = client.post("/api/auth/google/register", json=edited)
    assert r.status_code == 201 and r.json()["state"] == "activo"
    assert r.json()["username"] == "nunezb"  # the names as edited in the form
    assert "risqit_session=" in r.headers["set-cookie"]
    me = client.get("/api/auth/me").json()
    assert me["profile"]["name"] == "Investigador" and me["google"] is True
    assert len(events(db, EventType.GOOGLE_LOGIN)) == 1


def test_closed_mode_refuses_new_google_accounts(client, fake, db):
    set_mode(db, "cerrado")
    assert location(google_login(client, fake, "sub-c", synthetic_address())) == (
        "/login?google=cerrado"
    )
    [event] = events(db, EventType.REGISTRATION_REQUESTED)
    assert event.detail["motivo"] == "registro_cerrado" and event.detail["metodo"] == "google"
    # closed between the callback and the form: 403 and the waiting identity is dropped
    set_mode(db, "con_aprobacion")
    assert location(google_login(client, fake, "sub-c", synthetic_address())) == (
        "/registro/google"
    )
    set_mode(db, "cerrado")
    r = client.post("/api/auth/google/register", json=SIGNUP)
    assert r.status_code == 403
    assert client.get("/api/auth/google/pending").status_code == 404
    assert db.execute(select(User.id).where(User.google_subject == "sub-c")).first() is None


def test_register_needs_the_identity_from_this_browser(client, fake):
    r = client.post("/api/auth/google/register", json=SIGNUP)
    assert r.status_code == 400


def test_google_names_are_required_in_the_form(client, fake, db):
    google_login(client, fake, "sub-nn", synthetic_address(), given_name=None, family_name=None)
    waiting = client.get("/api/auth/google/pending").json()
    assert waiting["given_names"] is None and waiting["surnames"] is None
    r = client.post("/api/auth/google/register", json={**SIGNUP, "surnames": "  "})
    assert r.status_code == 422 and "apellido" in r.json()["detail"]
    assert client.post("/api/auth/google/register", json=SIGNUP).status_code == 201


# --- linking an existing account ----------------------------------------------------------------


def test_same_email_links_only_after_a_password_login(client, fake, db):
    owner = make_user(db, "synthetic-owner", "Investigador")
    address = synthetic_address()
    db.execute(update(User).where(User.id == owner.id).values(email=address))
    db.commit()

    assert location(google_login(client, fake, "sub-owner", address)) == "/login?google=vincular"
    assert client.get("/api/auth/me").status_code == 401  # no session from Google alone
    assert client.get("/api/auth/google/pending").json()["purpose"] == "vincular"
    assert get_user(db, id=owner.id).google_subject is None
    # Logging in as someone else in that browser links nothing (and drops the identity).
    make_user(db, "synthetic-other", "Investigador")
    r = login(client, "synthetic-other")
    assert r.status_code == 200 and r.json()["google"] is False
    assert events(db, EventType.GOOGLE_LINKED) == []
    assert client.get("/api/auth/google/pending").status_code == 404
    client.post("/api/auth/logout")

    assert location(google_login(client, fake, "sub-owner", address)) == "/login?google=vincular"
    r = login(client, "synthetic-owner")
    assert r.status_code == 200 and r.json()["google"] is True
    assert r.json()["has_password"] is True
    [event] = events(db, EventType.GOOGLE_LINKED)
    assert event.user_id == owner.id and event.detail["correo"] == address
    client.post("/api/auth/logout")

    other_browser = new_client()
    assert location(google_login(other_browser, fake, "sub-owner", address)) == "/"
    assert other_browser.get("/api/auth/me").json()["username"] == "synthetic-owner"
    assert login(new_client(), "synthetic-owner").status_code == 200  # the password still works


def test_an_account_linked_to_another_google_account_is_not_taken_over(client, fake, db):
    owner = make_user(db, "synthetic-linked", "Investigador")
    address = synthetic_address()
    db.execute(
        update(User).where(User.id == owner.id).values(email=address, google_subject="sub-1")
    )
    db.commit()
    r = google_login(client, fake, "sub-2", address)
    assert location(r) == "/login?google=otra_cuenta"
    assert get_user(db, id=owner.id).google_subject == "sub-1"


def test_deactivated_google_account_cannot_log_in(client, fake, db):
    set_mode(db, "abierto")
    google_login(client, fake, "sub-off", synthetic_address())
    client.post("/api/auth/google/register", json=SIGNUP)
    client.post("/api/auth/logout")
    account = get_user(db, google_subject="sub-off")
    db.execute(update(User).where(User.id == account.id).values(active=False))
    db.commit()
    assert location(google_login(client, fake, "sub-off", account.email)) == "/login?google=error"


# --- no local password ------------------------------------------------------------------------


def test_google_accounts_have_no_password_to_use_change_or_recover(client, fake, db):
    set_mode(db, "abierto")
    address = synthetic_address()
    google_login(client, fake, "sub-np", address)
    client.post("/api/auth/google/register", json=SIGNUP)
    account = get_user(db, google_subject="sub-np")
    r = client.post(
        "/api/auth/password",
        json={"current_password": "cualquier cosa sintética", "new_password": PASSWORD},
    )
    assert r.status_code == 400 and "Google" in r.json()["detail"]
    client.post("/api/auth/logout")
    assert login(new_client(), account.username, "cualquier cosa sintética").status_code == 401

    stranger = new_client()
    assert stranger.post("/api/auth/recovery", json={"identifier": address}).status_code == 202
    [event] = events(db, EventType.RECOVERY_REQUESTED)
    assert event.detail["emitida"] is False and event.detail["motivo"] == "sin_contrasena_local"

    admin = logged_in(db, "synthetic-admin")
    refused = admin.post(f"/api/users/{account.id}/recovery")
    assert refused.status_code == 422 and "Google" in refused.json()["detail"]
    # An administrator can still give the account a password (then it has both).
    r = admin.patch(f"/api/users/{account.id}", json={"password": PASSWORD})
    assert r.status_code == 200 and r.json()["has_password"] is True


# --- guided tour ------------------------------------------------------------------------------


def test_tour_is_offered_until_completed_and_can_be_reset(db):
    c = logged_in(db, "synthetic-tour", "Lector")
    assert c.get("/api/auth/me").json()["tour_completed"] is False
    r = c.put("/api/auth/me/tour", json={"completed": True})
    assert r.status_code == 200 and r.json()["tour_completed"] is True
    first = get_user(db, username="synthetic-tour").tour_completed_at
    assert first is not None
    assert c.put("/api/auth/me/tour", json={"completed": True}).json()["tour_completed"] is True
    assert get_user(db, username="synthetic-tour").tour_completed_at == first  # kept
    assert c.put("/api/auth/me/tour", json={"completed": False}).json()["tour_completed"] is False
    assert new_client().put("/api/auth/me/tour", json={"completed": True}).status_code == 401
