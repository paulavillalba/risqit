"""CLI create-admin and the audit listing."""

import io

import pytest
from sqlalchemy import select

from app.cli.__main__ import create_admin, main
from app.db.enums import EventType, Permission
from app.db.models import AuditEvent, User
from app.security.passwords import PasswordPolicyError
from tests.conftest import PASSWORD, logged_in, login, new_client


def test_create_admin_from_stdin(db_url, db, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO(PASSWORD + "\n"))
    assert main(["create-admin", "--username", "Synthetic-Root", "--password-stdin"]) == 0
    user = db.execute(select(User).where(User.username == "synthetic-root")).scalar_one()
    assert user.profile.name == "Administrador"
    event = db.execute(select(AuditEvent)).scalar_one()
    assert event.event_type == EventType.USER_CREATED and event.detail["origen"] == "cli"
    me = new_client()
    login(me, "synthetic-root")
    assert len(me.get("/api/auth/me").json()["permissions"]) == len(Permission)


def test_create_admin_rejects_weak_password_and_duplicates(db_url, db, monkeypatch):
    with pytest.raises(PasswordPolicyError):
        create_admin(db, "synthetic-root", "corta")
    create_admin(db, "synthetic-root", PASSWORD)
    with pytest.raises(ValueError, match="Ya existe"):
        create_admin(db, "synthetic-root", PASSWORD)
    monkeypatch.setattr("sys.stdin", io.StringIO("qwerty123456\n"))
    assert main(["create-admin", "--username", "synthetic-2", "--password-stdin"]) == 1


def test_audit_listing_filters_and_paginates(db_url, db):
    auditor = logged_in(db, "synthetic-auditor")  # Administrador: the only seeded audit reader
    for _ in range(3):
        login(new_client(), "synthetic-nobody", "wrong-password-123")
    page = auditor.get("/api/audit", params={"type": "inicio_sesion_fallido", "page_size": 2})
    assert page.status_code == 200
    body = page.json()
    assert body["total"] == 3 and len(body["items"]) == 2
    assert all(i["type"] == "inicio_sesion_fallido" for i in body["items"])
    second = auditor.get(
        "/api/audit", params={"type": "inicio_sesion_fallido", "page_size": 2, "page": 2}
    ).json()
    assert len(second["items"]) == 1
    me = auditor.get("/api/auth/me").json()["id"]
    mine = auditor.get("/api/audit", params={"user_id": me}).json()
    assert mine["total"] == 1 and mine["items"][0]["username"] == "synthetic-auditor"
    ids = [i["id"] for i in auditor.get("/api/audit").json()["items"]]
    assert ids == sorted(ids, reverse=True)  # newest first
