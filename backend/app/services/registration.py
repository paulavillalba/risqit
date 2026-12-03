"""Self-registration and its approval (contract 3.1.0, RF-AUT-04).

Each installation chooses how accounts are created with the `registro_usuarios` setting:

- con_aprobacion (default): the account is created `pendiente` and cannot log in until someone
  with "gestionar usuarios" approves it (choosing its profile) or rejects it. Those users are
  told by email when a request arrives; the applicant is told when it is resolved.
- abierto: the account is `activo` at once, with the Investigador profile. If that profile no
  longer exists or is inactive, the account is created pending instead (never with another
  profile, which could grant more than intended).
- cerrado: only administrators create accounts; the endpoint answers 403.

Applicants choose their own password, so they are never flagged for the forced change. Every
attempt is audited (`solicitud_registro`, with its outcome) and, like password recovery, at most
10 attempts per IP address are accepted in 15 minutes (counted from the audit log).
"""

from dataclasses import dataclass

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.enums import EventType, Permission, RegistrationMode, SettingKey, UserState
from app.db.models import AuditEvent, PermissionRow, Profile, ProfilePermission, Setting, User
from app.security import passwords
from app.services import audit, auth, emailaddr, fullname
from app.services.mail import OUTBOX, MailJob
from app.services.recovery import WINDOW, _esc, _layout, link_origin

MAX_PER_IP = 10  # same limit and window as password recovery
REASON_MAX = 500
DEFAULT_PROFILE = "Investigador"

PENDING_LOGIN = "Tu cuenta está pendiente de aprobación."
REJECTED_LOGIN = "Tu solicitud de cuenta fue rechazada."
CLOSED = (
    "El registro de cuentas está cerrado en esta instalación. Pedile una cuenta a un administrador."
)
RATE_LIMITED = (
    "Hubo demasiados intentos de registro desde esta dirección. Esperá unos minutos y volvé a "
    "intentar."
)
CREATED_PENDING = (
    "Recibimos tu solicitud. Un administrador la va a revisar y te vamos a avisar por correo "
    "cuando la apruebe."
)
CREATED_ACTIVE = "Tu cuenta quedó creada. Ya podés iniciar sesión."


class RegistrationError(ValueError):
    """Refused registration: HTTP status and a message in Spanish."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Registered:
    user: User
    message: str
    mails: list[MailJob]


def current_mode(db: Session) -> RegistrationMode:
    value = db.execute(
        select(Setting.value).where(Setting.key == SettingKey.REGISTRATION_MODE)
    ).scalar_one_or_none()
    try:
        return RegistrationMode(value)
    except ValueError:
        return RegistrationMode.WITH_APPROVAL


def normalize_reason(value: str | None, *, required: bool) -> str | None:
    text = " ".join((value or "").split())
    if not text:
        if required:
            raise RegistrationError(422, "Contanos para qué vas a usar la plataforma.")
        return None
    if len(text) > REASON_MAX:
        raise RegistrationError(422, f"El texto puede tener hasta {REASON_MAX} caracteres.")
    return text


def default_profile(db: Session) -> Profile | None:
    """The Investigador profile, if it exists and is active."""
    return db.execute(
        select(Profile).where(Profile.name == DEFAULT_PROFILE, Profile.active)
    ).scalar_one_or_none()


def _placeholder_profile(db: Session) -> Profile:
    """Profile stored with a pending account (it grants nothing while the account is inactive;
    the approver chooses the real one): Investigador, else the profile with fewest permissions."""
    found = default_profile(db)
    if found is not None:
        return found
    counts = (
        select(Profile, func.count(ProfilePermission.id).label("n"))
        .outerjoin(ProfilePermission, ProfilePermission.profile_id == Profile.id)
        .group_by(Profile.id)
        .order_by(Profile.active.desc(), "n", Profile.id)
    )
    return db.execute(counts).first()[0]


def _recent_from_ip(db: Session, ip: str) -> int:
    return db.execute(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.event_type == EventType.REGISTRATION_REQUESTED,
            AuditEvent.occurred_at >= auth.now() - WINDOW,
            AuditEvent.ip == ip,
        )
    ).scalar_one()


def _refuse(
    db: Session, request: Request | None, detail: dict, reason: str, error: RegistrationError
):
    audit.record(
        db,
        EventType.REGISTRATION_REQUESTED,
        user_id=None,
        request=request,
        detail={**detail, "exito": False, "motivo": reason},
    )
    db.commit()
    return error


def register(
    db: Session,
    *,
    username: str,
    email: str,
    password: str,
    full_name: str | None,
    reason: str | None,
    request: Request | None,
) -> Registered:
    """Create the account according to the mode, audit it and send the notifications.
    Raises RegistrationError (403 closed, 409 taken, 422 invalid, 429 rate limit)."""
    from app.api.users import USERNAME_RE  # one definition of the username rule

    name = auth.normalize_username(username)
    detail: dict = {"nombreUsuario": name[:100]}
    ip = audit.client_ip(request)
    if ip is not None and _recent_from_ip(db, ip) >= MAX_PER_IP:
        raise _refuse(db, request, detail, "limite_ip", RegistrationError(429, RATE_LIMITED))
    mode = current_mode(db)
    detail["modo"] = mode.value
    if mode == RegistrationMode.CLOSED:
        raise _refuse(db, request, detail, "registro_cerrado", RegistrationError(403, CLOSED))
    try:
        if not USERNAME_RE.match(name):
            raise RegistrationError(
                422,
                "El nombre de usuario debe tener entre 3 y 50 caracteres: letras minúsculas, "
                "números, punto, guion o guion bajo.",
            )
        try:
            address = emailaddr.normalize(email)
            display = fullname.normalize(full_name)
            passwords.check_policy(password, name)
        except (emailaddr.EmailError, fullname.FullNameError, passwords.PasswordPolicyError) as exc:
            raise RegistrationError(422, str(exc)) from exc
        if address is None:
            raise RegistrationError(
                422,
                "El correo es obligatorio: lo necesitan el aviso de aprobación y la "
                "recuperación de contraseña.",
            )
        motive = normalize_reason(reason, required=True)
    except RegistrationError as exc:
        raise _refuse(db, request, detail, "datos_invalidos", exc) from None

    if db.execute(select(User.id).where(User.username == name)).first():
        raise _refuse(
            db,
            request,
            detail,
            "nombre_en_uso",
            RegistrationError(409, "Ese nombre de usuario ya está en uso. Elegí otro."),
        )
    if db.execute(select(User.id).where(User.email == address)).first():
        raise _refuse(
            db,
            request,
            detail,
            "correo_en_uso",
            RegistrationError(
                409,
                "Ese correo ya está registrado. Si es tuyo, iniciá sesión o recuperá la "
                "contraseña.",
            ),
        )

    return _create(
        db,
        request,
        detail,
        mode,
        username=name,
        email=address,
        full_name=display,
        password_hash=passwords.hash_password(password),
        google_subject=None,
        motive=motive,
    )


def _create(
    db: Session,
    request: Request | None,
    detail: dict,
    mode: RegistrationMode,
    *,
    username: str,
    email: str,
    full_name: str | None,
    password_hash: str | None,
    google_subject: str | None,
    motive: str | None,
) -> Registered:
    """Create the account in the state the mode gives it, audit it, commit and notify."""
    profile = default_profile(db) if mode == RegistrationMode.OPEN else None
    state = UserState.ACTIVE if profile is not None else UserState.PENDING
    if profile is None:
        profile = _placeholder_profile(db)
    user = User(
        username=username,
        full_name=full_name,
        email=email,
        password_hash=password_hash,
        google_subject=google_subject,
        profile_id=profile.id,
        state=state,
        active=state == UserState.ACTIVE,
        registration_reason=motive,
        must_change_password=False,  # they chose it themselves (or have none: Google)
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:  # a concurrent registration took the name or the email
        db.rollback()
        raise _refuse(
            db,
            request,
            detail,
            "nombre_o_correo_en_uso",
            RegistrationError(409, "Ese nombre de usuario o ese correo ya está en uso."),
        ) from None
    audit.record(
        db,
        EventType.REGISTRATION_REQUESTED,
        user_id=user.id,
        request=request,
        detail={
            **detail,
            "exito": True,
            "idUsuario": user.id,
            "correo": email,
            "estado": state.value,
            "nombrePerfil": profile.name if state == UserState.ACTIVE else None,
            **(
                {
                    "modoAplicado": "con_aprobacion",
                    "motivoModo": "perfil_investigador_no_disponible",
                }
                if mode == RegistrationMode.OPEN and state == UserState.PENDING
                else {}
            ),
        },
    )
    db.commit()
    db.refresh(user)
    mails = notify_admins(db, user, request) if state == UserState.PENDING else []
    return Registered(user, CREATED_ACTIVE if state == UserState.ACTIVE else CREATED_PENDING, mails)


def register_google(
    db: Session,
    *,
    subject: str,
    email: str,
    full_name: str | None,
    reason: str | None,
    request: Request | None,
) -> Registered:
    """ "Continuar con Google" for a new person (contract 3.2.0): the same modes, limit and
    audit as the form, with the verified Google email, no local password and a username taken
    from the email. Raises RegistrationError like `register`."""
    detail: dict = {"metodo": "google", "correo": email}
    ip = audit.client_ip(request)
    if ip is not None and _recent_from_ip(db, ip) >= MAX_PER_IP:
        raise _refuse(db, request, detail, "limite_ip", RegistrationError(429, RATE_LIMITED))
    mode = current_mode(db)
    detail["modo"] = mode.value
    if mode == RegistrationMode.CLOSED:
        raise _refuse(db, request, detail, "registro_cerrado", RegistrationError(403, CLOSED))
    try:
        motive = normalize_reason(reason, required=True)
    except RegistrationError as exc:
        raise _refuse(db, request, detail, "datos_invalidos", exc) from None
    if db.execute(
        select(User.id).where((User.google_subject == subject) | (User.email == email))
    ).first():
        raise _refuse(
            db,
            request,
            detail,
            "correo_en_uso",
            RegistrationError(
                409,
                "Ya hay una cuenta con esa cuenta de Google o con ese correo: iniciá sesión.",
            ),
        )
    try:
        display = fullname.normalize(full_name)
    except fullname.FullNameError:
        display = None  # Google's display name is a convenience, never a reason to refuse
    username = username_for(db, email)
    detail["nombreUsuario"] = username
    return _create(
        db,
        request,
        detail,
        mode,
        username=username,
        email=email,
        full_name=display,
        password_hash=None,
        google_subject=subject,
        motive=motive,
    )


def username_for(db: Session, email: str) -> str:
    """A free username from the email's local part: lower case, only the allowed characters
    (letters, digits, dot, hyphen, underscore), 3 to 50 long, with -2, -3… if it is taken."""
    local = email.split("@", 1)[0].lower()
    base = "".join(c if c.isascii() and (c.isalnum() or c in "._-") else "." for c in local)
    base = ".".join(part for part in base.split(".") if part).strip("._-")[:44] or "usuario"
    if len(base) < 3:
        base = f"{base}.usuario"
    candidate, n = base, 1
    while db.execute(select(User.id).where(User.username == candidate)).first():
        n += 1
        candidate = f"{base}-{n}"
    return candidate


def approver_addresses(db: Session) -> list[tuple[int, str, str]]:
    """(id, email, display name) of every active user who can manage users and has an email."""
    rows = db.execute(
        select(User)
        .join(Profile, Profile.id == User.profile_id)
        .join(ProfilePermission, ProfilePermission.profile_id == Profile.id)
        .join(PermissionRow, PermissionRow.id == ProfilePermission.permission_id)
        .where(
            PermissionRow.code == Permission.MANAGE_USERS.value,
            Profile.active,
            User.active,
            User.state == UserState.ACTIVE,
            User.email.is_not(None),
        )
        .order_by(User.id)
    ).scalars()
    return [(u.id, u.email, u.full_name or u.username) for u in rows]


def notify_admins(db: Session, applicant: User, request: Request | None) -> list[MailJob]:
    origin = link_origin(request)
    jobs = []
    for admin_id, address, admin_name in approver_addresses(db):
        subject, text, html = request_email(admin_name, applicant, origin)
        jobs.append(
            OUTBOX.send(
                kind="solicitud_registro",
                to=address,
                subject=subject,
                text=text,
                html=html,
                actor_id=applicant.id,
                audit_detail={"idUsuario": applicant.id, "destinatario": admin_id},
            )
        )
    return jobs


def approve(
    db: Session, user: User, profile: Profile, *, actor: int, request: Request
) -> MailJob | None:
    """Activate a pending (or previously rejected) account with `profile`. The caller has
    already checked the profile can be assigned by the actor. Commits and emails the user."""
    before = user.state
    user.state = UserState.ACTIVE
    user.active = True
    user.rejection_reason = None
    user.profile_id = profile.id
    user.failed_attempts = 0
    user.locked_until = None
    audit.record(
        db,
        EventType.REGISTRATION_APPROVED,
        user_id=actor,
        request=request,
        detail={
            "idUsuario": user.id,
            "nombreUsuario": user.username,
            "estadoAnterior": before.value,
            "idPerfil": profile.id,
            "nombrePerfil": profile.name,
        },
    )
    db.commit()
    db.refresh(user)
    if not user.email:
        return None
    subject, text, html = approved_email(user, profile.name, link_origin(request))
    return OUTBOX.send(
        kind="aprobacion_registro",
        to=user.email,
        subject=subject,
        text=text,
        html=html,
        actor_id=actor,
        audit_detail={"idUsuario": user.id},
    )


def reject(
    db: Session, user: User, reason: str | None, *, actor: int, request: Request
) -> MailJob | None:
    """Reject a pending account (it is kept, so the name and email stay reserved and an
    administrator can still approve it later). Commits and emails the user."""
    note = normalize_reason(reason, required=False)
    user.state = UserState.REJECTED
    user.active = False
    user.rejection_reason = note
    auth.revoke_user_sessions(db, user.id)
    audit.record(
        db,
        EventType.REGISTRATION_REJECTED,
        user_id=actor,
        request=request,
        detail={"idUsuario": user.id, "nombreUsuario": user.username, "motivo": note},
    )
    db.commit()
    db.refresh(user)
    if not user.email:
        return None
    subject, text, html = rejected_email(user, note)
    return OUTBOX.send(
        kind="rechazo_registro",
        to=user.email,
        subject=subject,
        text=text,
        html=html,
        actor_id=actor,
        audit_detail={"idUsuario": user.id},
    )


# --- messages --------------------------------------------------------------------------------

FOOTER = "RisQit — Plataforma de experimentación clásico-cuántica\n"


def request_email(admin_name: str, applicant: User, origin: str) -> tuple[str, str, str]:
    link = f"{origin}/admin/usuarios?pestana=solicitudes"
    who = applicant.full_name or applicant.username
    subject = f"RisQit: {applicant.username} pidió una cuenta"
    text = (
        f"Hola, {admin_name}:\n\n"
        f"{who} (usuario {applicant.username}, {applicant.email}) pidió una cuenta en RisQit.\n\n"
        f"Para qué la va a usar:\n{applicant.registration_reason}\n\n"
        f"Aprobala o rechazala en Administración › Usuarios › Solicitudes:\n{link}\n\n"
        "Te llega este correo porque podés gestionar usuarios.\n\n" + FOOTER
    )
    html = _layout(
        f"""<p style="margin:0 0 12px">Hola, {_esc(admin_name)}:</p>
<p style="margin:0 0 16px"><strong>{_esc(who)}</strong> (usuario
<strong>{_esc(applicant.username)}</strong>, {_esc(applicant.email or "")}) pidió una cuenta.</p>
<p style="margin:0 0 6px;color:#464c6e;font-size:13px">Para qué la va a usar</p>
<p style="margin:0 0 20px;padding:12px;background:#f6f5ff;border-radius:8px">
{_esc(applicant.registration_reason or "")}</p>
<p style="margin:0 0 24px"><a href="{_esc(link)}" style="display:inline-block;background:#6d28d9;
color:#ffffff;text-decoration:none;padding:12px 20px;border-radius:8px;font-weight:600">
Ver solicitudes</a></p>
<p style="margin:0;color:#464c6e;font-size:13px">Te llega este correo porque podés gestionar
usuarios.</p>"""
    )
    return subject, text, html


def approved_email(user: User, profile_name: str, origin: str) -> tuple[str, str, str]:
    link = f"{origin}/login"
    name = user.full_name or user.username
    subject = "RisQit: tu cuenta fue aprobada"
    text = (
        f"Hola, {name}:\n\n"
        f"Tu cuenta de RisQit (usuario {user.username}) fue aprobada con el perfil "
        f"{profile_name}. Ya podés iniciar sesión con la contraseña que elegiste:\n{link}\n\n"
        + FOOTER
    )
    html = _layout(
        f"""<p style="margin:0 0 12px">Hola, {_esc(name)}:</p>
<p style="margin:0 0 20px">Tu cuenta (usuario <strong>{_esc(user.username)}</strong>) fue
aprobada con el perfil <strong>{_esc(profile_name)}</strong>. Ya podés iniciar sesión con la
contraseña que elegiste.</p>
<p style="margin:0"><a href="{_esc(link)}" style="display:inline-block;background:#6d28d9;
color:#ffffff;text-decoration:none;padding:12px 20px;border-radius:8px;font-weight:600">
Iniciar sesión</a></p>"""
    )
    return subject, text, html


def rejected_email(user: User, note: str | None) -> tuple[str, str, str]:
    name = user.full_name or user.username
    subject = "RisQit: tu solicitud de cuenta no fue aprobada"
    reason_text = f"Motivo: {note}\n\n" if note else ""
    text = (
        f"Hola, {name}:\n\n"
        f"Tu solicitud de cuenta en RisQit (usuario {user.username}) no fue aprobada.\n\n"
        f"{reason_text}Si creés que es un error, escribile al administrador de la instalación.\n\n"
        + FOOTER
    )
    reason_html = (
        f'<p style="margin:0 0 16px;padding:12px;background:#f6f5ff;border-radius:8px">'
        f"Motivo: {_esc(note)}</p>"
        if note
        else ""
    )
    html = _layout(
        f"""<p style="margin:0 0 12px">Hola, {_esc(name)}:</p>
<p style="margin:0 0 16px">Tu solicitud de cuenta (usuario
<strong>{_esc(user.username)}</strong>) no fue aprobada.</p>
{reason_html}<p style="margin:0;color:#464c6e;font-size:13px">Si creés que es un error,
escribile al administrador de la instalación.</p>"""
    )
    return subject, text, html
