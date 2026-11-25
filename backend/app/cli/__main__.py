"""Admin CLI: `python -m app.cli create-admin [--username NAME] [--password-stdin]` and
`python -m app.cli selfcheck [--wait SECONDS]` (startup self-check of the active models).

Creates the first user with the seeded "Administrador" profile. The password is asked twice
interactively (or read from stdin for automation) and must pass the password policy.
"""

import argparse
import getpass
import os
import sys

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.enums import EventType
from app.db.models import Profile, User
from app.db.session import get_engine
from app.registry import selfcheck
from app.security import passwords
from app.services import audit
from app.services.auth import normalize_username

ADMIN_PROFILE = "Administrador"


def create_admin(db: Session, username: str, password: str) -> User:
    username = normalize_username(username)
    passwords.check_policy(password, username)
    profile = db.execute(
        select(Profile).where(func.lower(Profile.name) == ADMIN_PROFILE.lower())
    ).scalar_one_or_none()
    if profile is None or not profile.active:
        raise ValueError(f"No existe el perfil activo '{ADMIN_PROFILE}'.")
    if db.execute(select(User).where(User.username == username)).scalar_one_or_none():
        raise ValueError(f"Ya existe el usuario '{username}'.")
    user = User(
        username=username, password_hash=passwords.hash_password(password), profile_id=profile.id
    )
    db.add(user)
    db.flush()
    audit.record(
        db,
        EventType.USER_CREATED,
        user_id=None,
        detail={
            "idUsuario": user.id,
            "nombreUsuario": username,
            "idPerfil": profile.id,
            "nombrePerfil": profile.name,
            "origen": "cli",
        },
    )
    db.commit()
    return user


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Contraseña (mínimo 12 caracteres): ")
    if first != getpass.getpass("Repetila: "):
        raise ValueError("Las contraseñas no coinciden.")
    return first


def run_selfcheck(wait_s: float) -> int:
    payload, found = selfcheck.wait_and_check(wait_s)
    for m in (payload or {}).get("models", []):
        state = f"cargado ({m['version']})" if m["loaded"] else "NO cargado"
        print(f"  {m['model_type']:<5} {m['task']:<11} {state}")
    if found:
        print("Autocomprobación FALLIDA: hay modelos activos sin cargar.", file=sys.stderr)
        for problem in found:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print("Autocomprobación correcta: los 6 modelos activos están cargados.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="Administración de RisQit")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-admin", help="Crea un usuario con el perfil Administrador")
    create.add_argument("--username", default=os.environ.get("ADMIN_BOOTSTRAP_USER", "admin"))
    create.add_argument("--password-stdin", action="store_true")
    check = sub.add_parser(
        "selfcheck", help="Comprueba que la API cargó todos los modelos activos al iniciar"
    )
    check.add_argument("--wait", type=float, default=90.0, help="segundos de espera del informe")
    args = parser.parse_args(argv)
    if args.command == "selfcheck":
        return run_selfcheck(args.wait)

    try:
        password = _read_password(args.password_stdin)
        with Session(get_engine(), expire_on_commit=False) as db:
            user = create_admin(db, args.username, password)
    except (ValueError, passwords.PasswordPolicyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Usuario '{user.username}' creado con el perfil {ADMIN_PROFILE}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
