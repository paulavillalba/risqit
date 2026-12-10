"""Admin CLI: `python -m app.cli create-admin [--username NAME] [--nombres X --apellidos Y]
[--password-stdin]` and
`python -m app.cli selfcheck [--wait SECONDS]` (startup self-check of the active models) and
`python -m app.cli heartbeat {cuantico,entrenamiento} [--max-age SECONDS]` (Docker healthcheck
of the quantum worker and the trainer) and
`python -m app.cli synthetic-stream [--rows N] [--out DIR]` (a SYNTHETIC simulated stream for the
throwaway e2e stack; the real one comes from `make stream`).

Creates the first user with the seeded "Administrador" profile. The password is asked twice
interactively (or read from stdin for automation) and must pass the password policy. Since
contract 4.0.0 the given names and surnames are asked too (or passed with --nombres and
--apellidos); with --password-stdin and no names they stay empty and the interface asks for them
at the first login.
"""

import argparse
import getpass
import os
import sys

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.enums import EventType, JobState, WorkerType
from app.db.models import (
    Classification,
    DatasetClassification,
    Profile,
    Training,
    User,
    Worker,
)
from app.db.session import get_engine
from app.registry import selfcheck
from app.security import passwords
from app.services import audit, fullname
from app.services.auth import normalize_username

ADMIN_PROFILE = "Administrador"


def create_admin(
    db: Session,
    username: str,
    password: str,
    given_names: str | None = None,
    surnames: str | None = None,
) -> User:
    username = normalize_username(username)
    names: tuple[str | None, str | None] = (None, None)
    if given_names or surnames:
        names = fullname.normalize_names(given_names, surnames)
    passwords.check_policy(password, username)
    profile = db.execute(
        select(Profile).where(func.lower(Profile.name) == ADMIN_PROFILE.lower())
    ).scalar_one_or_none()
    if profile is None or not profile.active:
        raise ValueError(f"No existe el perfil activo '{ADMIN_PROFILE}'.")
    if db.execute(select(User).where(User.username == username)).scalar_one_or_none():
        raise ValueError(f"Ya existe el usuario '{username}'.")
    user = User(
        username=username,
        given_names=names[0],
        surnames=names[1],
        password_hash=passwords.hash_password(password),
        profile_id=profile.id,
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
    if (payload or {}).get("results_only"):
        print(
            "Autocomprobación correcta en modo solo resultados: no hay artefactos en ./artifacts, "
            "así que el Panel muestra el experimento de referencia pero no se puede clasificar. "
            "Para clasificar, obtené los modelos (README, «Obtener los modelos del experimento de "
            "referencia») y reiniciá la API."
        )
    else:
        print("Autocomprobación correcta: los 6 modelos activos están cargados.")
    print("Orígenes permitidos (PUBLIC_ORIGIN): " + ", ".join(get_settings().allowed_origins))
    return 0


# Queues each worker type takes jobs from: while one of its jobs is in progress the loop does
# not beat (a lab training can take minutes), and that is "busy", not "dead".
BUSY_QUEUES = {
    WorkerType.QUANTUM: (Classification,),
    WorkerType.TRAINING: (Training, DatasetClassification),
}


def heartbeat_status(db: Session, worker_type: WorkerType, max_age_s: float) -> tuple[bool, str]:
    """Healthy if the worker beat in the last `max_age_s` seconds or one of its jobs is in
    progress. Ages are measured with the database clock (the same one that stamps the beat)."""
    age = db.execute(
        select(func.extract("epoch", func.now() - Worker.heartbeat_at)).where(
            Worker.worker_type == worker_type
        )
    ).scalar()
    if age is not None and float(age) <= max_age_s:
        return True, f"latido hace {float(age):.0f} s"
    for cls in BUSY_QUEUES[worker_type]:
        running = db.execute(
            select(func.count()).select_from(cls).where(cls.state == JobState.RUNNING)
        ).scalar_one()
        if running:
            return True, f"ocupado con {running} tarea(s) de {cls.__tablename__}"
    seen = "sin latido registrado" if age is None else f"último latido hace {float(age):.0f} s"
    return False, f"{seen} y sin tareas en proceso"


def run_heartbeat(worker_type: WorkerType, max_age_s: float) -> int:
    try:
        with Session(get_engine()) as db:
            ok, detail = heartbeat_status(db, worker_type, max_age_s)
    except Exception as exc:  # database unreachable: unhealthy, with the reason
        ok, detail = False, f"no se pudo consultar la base: {exc}"
    print(f"{worker_type.value}: {detail}", file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def run_synthetic_stream(rows: int, out: str | None) -> int:
    """Write a SYNTHETIC stream (tests and the throwaway e2e stack only) for the active
    multiclass models' attributes, at STREAM_DIR or --out."""
    from pathlib import Path

    from app.db.enums import ModelType, Task
    from app.registry.store import STORE
    from app.sensor import synthetic
    from app.services import models as model_service

    with Session(get_engine(), expire_on_commit=False) as db:
        model_service.load_active(db, STORE)
    model = STORE.get(ModelType.RF, Task.MULTICLASS)
    if model is None:
        print("Error: no está cargado el Random Forest multiclase activo.", file=sys.stderr)
        return 1
    directory = Path(out or get_settings().stream_dir)
    synthetic.write(directory, model.features, rows, stats=synthetic.scaler_stats(model.model_obj))
    print(f"Tráfico SINTÉTICO de {rows} flujos escrito en {directory}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="Administración de RisQit")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-admin", help="Crea un usuario con el perfil Administrador")
    create.add_argument("--username", default=os.environ.get("ADMIN_BOOTSTRAP_USER", "admin"))
    create.add_argument("--password-stdin", action="store_true")
    create.add_argument("--nombres", default=None, help="Nombre(s) del administrador")
    create.add_argument("--apellidos", default=None, help="Apellido(s) del administrador")
    check = sub.add_parser(
        "selfcheck", help="Comprueba que la API cargó todos los modelos activos al iniciar"
    )
    check.add_argument("--wait", type=float, default=90.0, help="segundos de espera del informe")
    beat = sub.add_parser(
        "heartbeat", help="Healthcheck: el trabajador latió hace poco o está ocupado con una tarea"
    )
    beat.add_argument("worker_type", choices=[t.value for t in WorkerType])
    beat.add_argument("--max-age", type=float, default=90.0, help="antigüedad máxima del latido")
    stream = sub.add_parser(
        "synthetic-stream",
        help="Escribe un tráfico simulado SINTÉTICO (solo pruebas y e2e; nunca CIC-IDS2017)",
    )
    stream.add_argument("--rows", type=int, default=2000)
    stream.add_argument("--out", default=None, help="carpeta (por defecto STREAM_DIR)")
    args = parser.parse_args(argv)
    if args.command == "synthetic-stream":
        return run_synthetic_stream(args.rows, args.out)
    if args.command == "selfcheck":
        return run_selfcheck(args.wait)
    if args.command == "heartbeat":
        return run_heartbeat(WorkerType(args.worker_type), args.max_age)

    try:
        given, family = args.nombres, args.apellidos
        if not args.password_stdin:
            given = given or input("Nombre(s): ")
            family = family or input("Apellido(s): ")
        password = _read_password(args.password_stdin)
        with Session(get_engine(), expire_on_commit=False) as db:
            user = create_admin(db, args.username, password, given, family)
    except (ValueError, passwords.PasswordPolicyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Usuario '{user.username}' creado con el perfil {ADMIN_PROFILE}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
