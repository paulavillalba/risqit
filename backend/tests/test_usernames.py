"""Contract 4.0.0 (RF-AUT-01, RF-AUT-04, RF-USR-01): usernames assigned by the rule (surname +
initials, then 2, 3…), and login with the username or the email, with one lockout per account.
Every name is synthetic."""

import pytest
from sqlalchemy import update

from app.db.enums import EventType
from app.db.models import User
from app.security.constants import GENERIC_LOGIN_ERROR, MAX_FAILED_LOGINS
from app.services import usernames
from tests.conftest import PASSWORD, login, make_user, new_client
from tests.test_recovery_mail import events, synthetic_address


@pytest.mark.parametrize(
    ("given", "surnames", "expected"),
    [
        ("Paula", "Villalba", ["villalbap"]),
        ("Paula Daniela", "Villalba", ["villalbap", "villalbapd"]),
        ("Paula Daniela", "Villalba García", ["villalbap", "villalbapd"]),  # first surname only
        ("José Ángel", "Núñez Ibáñez", ["nunezj", "nunezja"]),  # accents stripped
        ("María del Carmen", "Pérez", ["perezm", "perezmc"]),  # particles skipped in given names
        ("Ana", "de la Fuente Ruiz", ["delafuentea"]),  # particles kept in the first surname
        ("Ana", "Pérez-Reverte", ["pereza"]),  # hyphenated: the part before the hyphen
        ("Ana", "O'Brien", ["obriena"]),
        ("  Ana   María ", "  Sintética   Prueba ", ["sinteticaa", "sinteticaam"]),
        ("Ana", "一二三", ["usuarioa"]),  # nothing usable: a neutral fallback
    ],
)
def test_candidates_follow_the_rule(given, surnames, expected):
    assert usernames.candidates(given, surnames) == expected
    for name in expected:
        assert usernames.USERNAME_RE.match(name)


def test_collisions_use_the_second_initial_then_numbers(db):
    assert usernames.suggest(db, "Paula Daniela", "Villalba") == "villalbap"
    make_user(db, "villalbap")
    assert usernames.suggest(db, "Paula Daniela", "Villalba") == "villalbapd"
    make_user(db, "villalbapd")
    assert usernames.suggest(db, "Paula Daniela", "Villalba") == "villalbapd2"
    make_user(db, "villalbapd2")
    assert usernames.suggest(db, "Paula Daniela", "Villalba") == "villalbapd3"
    # Without a second given name the numbers follow the first candidate.
    assert usernames.suggest(db, "Pedro", "Villalba") == "villalbap2"
    # The account being approved does not collide with its own reserved name.
    own = db.query(User).filter_by(username="villalbap").one()
    assert usernames.suggest(db, "Paula", "Villalba", exclude_id=own.id) == "villalbap"


def test_short_and_long_names_stay_within_the_format(db):
    assert usernames.suggest(db, "Pía", "O") == "op2"  # "op" is too short
    long = usernames.suggest(db, "Ana", "X" * 80)
    assert usernames.USERNAME_RE.match(long) and len(long) <= 50
    make_user(db, long)
    assert len(usernames.suggest(db, "Ana", "X" * 80)) <= 50


def test_check_reports_format_and_uniqueness(db):
    make_user(db, "sint-ocupado")
    assert usernames.check(db, "sint-libre") is None
    assert usernames.check(db, "sint-ocupado") == usernames.TAKEN_ERROR
    assert usernames.check(db, "ab") == usernames.FORMAT_ERROR
    assert usernames.check(db, "con espacio") == usernames.FORMAT_ERROR
    own = db.query(User).filter_by(username="sint-ocupado").one()
    assert usernames.check(db, "sint-ocupado", exclude_id=own.id) is None


# --- login with the username or the email ------------------------------------------------------


def with_email(db, username: str) -> str:
    make_user(db, username, "Investigador")
    address = synthetic_address()
    db.execute(update(User).where(User.username == username).values(email=address))
    db.commit()
    return address


def test_login_with_the_email_in_any_case(db):
    address = with_email(db, "sint-correo")
    for identifier in (address, address.upper(), f"  {address} "):
        c = new_client()
        r = login(c, identifier)
        assert r.status_code == 200, identifier
        assert r.json()["username"] == "sint-correo"
    assert login(new_client(), "sint-correo").status_code == 200


def test_unknown_email_and_wrong_password_get_the_same_message(db):
    address = with_email(db, "sint-generico")
    unknown = login(new_client(), "nadie@ejemplo.test")
    wrong = login(new_client(), address, "otra frase sintetica larga")
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json() == {"detail": GENERIC_LOGIN_ERROR}


def test_lockout_counts_per_account_whichever_identifier_is_used(db):
    address = with_email(db, "sint-bloqueo")
    for i in range(MAX_FAILED_LOGINS):
        identifier = address if i % 2 == 0 else "sint-bloqueo"
        assert login(new_client(), identifier, "frase incorrecta sintetica").status_code == 401
    # locked now: the right password fails with either identifier
    assert login(new_client(), address).status_code == 401
    assert login(new_client(), "sint-bloqueo").status_code == 401
    assert len(events(db, EventType.USER_LOCKED)) == 1
    motives = [e.detail["motivo"] for e in events(db, EventType.LOGIN_FAILED)]
    assert motives[-2:] == ["bloqueado", "bloqueado"]


def test_google_only_accounts_cannot_log_in_with_a_password(db):
    address = with_email(db, "sint-solo-google")
    db.execute(
        update(User)
        .where(User.username == "sint-solo-google")
        .values(password_hash=None, google_subject="sub-sintetico-x")
    )
    db.commit()
    assert login(new_client(), address, PASSWORD).status_code == 401
