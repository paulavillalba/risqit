"""Self-registration and its approval (contract 3.1.0, RF-AUT-04).

Each installation chooses how accounts are created with the `registro_usuarios` setting:

- con_aprobacion (default): the account is created `pendiente` and cannot log in until someone
  with "gestionar usuarios" approves it (choosing its profile) or rejects it. Those users are
  told by email when a request arrives; the applicant is told when it is resolved.
- abierto: the account is `activo` at once, with the Investigador profile. If that profile no
  longer exists or is inactive, the account is created pending instead (never with another
  profile, which could grant more than intended).
- cerrado: only administrators create accounts; the endpoint answers 403.

Since contract 4.0.0 applicants give their given names and surnames, not a username: RisQit
assigns it (`usernames.suggest`, surname + initials) when the account is created, so it stays
reserved; whoever approves sees the rule's proposal and may change it. In "abierto" mode the
username is shown on the success screen and in the welcome email.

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
from app.services import audit, auth, emailaddr, fullname, usernames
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


def created_active(username: str) -> str:
    return (
        f"Tu cuenta quedó creada con el usuario {username}. Ya podés iniciar sesión con ese "
        "usuario o con tu correo."
    )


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
    given_names: str,
    surnames: str,
    email: str,
    password: str,
    reason: str | None,
    request: Request | None,
) -> Registered:
    """Create the account according to the mode, audit it and send the notifications.
    Raises RegistrationError (403 closed, 409 taken, 422 invalid, 429 rate limit)."""
    detail: dict = {"correo": (email or "").strip().lower()[:254]}
    ip = audit.client_ip(request)
    if ip is not None and _recent_from_ip(db, ip) >= MAX_PER_IP:
        raise _refuse(db, request, detail, "limite_ip", RegistrationError(429, RATE_LIMITED))
    mode = current_mode(db)
    detail["modo"] = mode.value
    if mode == RegistrationMode.CLOSED:
        raise _refuse(db, request, detail, "registro_cerrado", RegistrationError(403, CLOSED))
    try:
        try:
            given, family = fullname.normalize_names(given_names, surnames)
            address = emailaddr.normalize(email)
        except (emailaddr.EmailError, fullname.FullNameError) as exc:
            raise RegistrationError(422, str(exc)) from exc
        if address is None:
            raise RegistrationError(
                422,
                "El correo es obligatorio: lo necesitan el aviso de aprobación y la "
                "recuperación de contraseña.",
            )
        username = usernames.suggest(db, given, family)
        try:
            passwords.check_policy(password, username, own=True)
        except passwords.PasswordPolicyError as exc:
            raise RegistrationError(422, str(exc)) from exc
        motive = normalize_reason(reason, required=True)
    except RegistrationError as exc:
        raise _refuse(db, request, detail, "datos_invalidos", exc) from None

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
    detail["nombreUsuario"] = username
    return _create(
        db,
        request,
        detail,
        mode,
        username=username,
        email=address,
        given_names=given,
        surnames=family,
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
    given_names: str,
    surnames: str,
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
        given_names=given_names,
        surnames=surnames,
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
            RegistrationError(
                409,
                "Ese correo ya está registrado, o hubo otro registro al mismo tiempo: volvé a "
                "intentar.",
            ),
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
    if state == UserState.PENDING:
        return Registered(user, CREATED_PENDING, notify_admins(db, user, request))
    return Registered(user, created_active(user.username), [welcome(user, profile.name, request)])


def welcome(user: User, profile_name: str, request: Request | None) -> MailJob:
    """The email of an account that is active at once ("abierto"): same content as the
    approval (the assigned username and how to sign in)."""
    subject, text, html = approved_email(user, profile_name, link_origin(request), welcome=True)
    return OUTBOX.send(
        kind="aprobacion_registro",
        to=user.email,
        subject=subject,
        text=text,
        html=html,
        actor_id=user.id,
        audit_detail={"idUsuario": user.id, "modo": "abierto"},
    )


def register_google(
    db: Session,
    *,
    subject: str,
    email: str,
    given_names: str | None,
    surnames: str | None,
    reason: str | None,
    request: Request | None,
) -> Registered:
    """ "Continuar con Google" for a new person (contract 3.2.0): the same modes, limit and
    audit as the form, with the verified Google email and no local password. The given names
    and surnames come from the Google profile and can be edited in the form (contract 4.0.0);
    the username follows the same rule. Raises RegistrationError like `register`."""
    detail: dict = {"metodo": "google", "correo": email}
    ip = audit.client_ip(request)
    if ip is not None and _recent_from_ip(db, ip) >= MAX_PER_IP:
        raise _refuse(db, request, detail, "limite_ip", RegistrationError(429, RATE_LIMITED))
    mode = current_mode(db)
    detail["modo"] = mode.value
    if mode == RegistrationMode.CLOSED:
        raise _refuse(db, request, detail, "registro_cerrado", RegistrationError(403, CLOSED))
    try:
        try:
            given, family = fullname.normalize_names(given_names, surnames)
        except fullname.FullNameError as exc:
            raise RegistrationError(422, str(exc)) from exc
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
    username = usernames.suggest(db, given, family)
    detail["nombreUsuario"] = username
    return _create(
        db,
        request,
        detail,
        mode,
        username=username,
        email=email,
        given_names=given,
        surnames=family,
        password_hash=None,
        google_subject=subject,
        motive=motive,
    )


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
    db: Session,
    user: User,
    profile: Profile,
    *,
    actor: int,
    request: Request,
    username: str | None = None,
) -> MailJob | None:
    """Activate a pending (or previously rejected) account with `profile` and, if given, the
    username the approver confirmed (already validated by the caller, like the profile).
    Commits and emails the user the assigned username."""
    before = user.state
    previous_username = user.username
    if username is not None:
        user.username = username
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
            **(
                {"nombreUsuarioAnterior": previous_username}
                if previous_username != user.username
                else {}
            ),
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


def _signin_lines(user: User) -> tuple[str, str]:
    """How the person signs in (text, html): with the username or the email and the password,
    or with Google if the account has no local password."""
    if user.password_hash is None:
        text = "Entrá con «Continuar con Google», con la misma cuenta de Google."
        return text, _esc(text)
    text = (
        f"Podés iniciar sesión con tu usuario ({user.username}) o con tu correo ({user.email}), "
        "y la contraseña que elegiste."
    )
    html = (
        f"Podés iniciar sesión con tu usuario (<strong>{_esc(user.username)}</strong>) o con tu "
        f"correo ({_esc(user.email or '')}), y la contraseña que elegiste."
    )
    return text, html


def request_email(admin_name: str, applicant: User, origin: str) -> tuple[str, str, str]:
    link = f"{origin}/admin/usuarios?pestana=solicitudes"
    who = applicant.full_name or applicant.username
    subject = f"RisQit: {who} pidió una cuenta"
    text = (
        f"Hola, {admin_name}:\n\n"
        f"{who} ({applicant.email}) pidió una cuenta en RisQit. Usuario propuesto: "
        f"{applicant.username} (lo podés cambiar al aprobar).\n\n"
        f"Para qué la va a usar:\n{applicant.registration_reason}\n\n"
        f"Aprobala o rechazala en Administración › Usuarios › Solicitudes:\n{link}\n\n"
        "Te llega este correo porque podés gestionar usuarios.\n\n" + FOOTER
    )
    html = _layout(
        f"""<p style="margin:0 0 12px">Hola, {_esc(admin_name)}:</p>
<p style="margin:0 0 16px"><strong>{_esc(who)}</strong> ({_esc(applicant.email or "")}) pidió
una cuenta. Usuario propuesto: <strong>{_esc(applicant.username)}</strong> (lo podés cambiar al
aprobar).</p>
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


def approved_email(
    user: User, profile_name: str, origin: str, *, welcome: bool = False
) -> tuple[str, str, str]:
    """Approval (or, with `welcome`, the account created at once in "abierto" mode): the
    assigned username and how to sign in."""
    link = f"{origin}/login"
    name = user.full_name or user.username
    subject = "RisQit: tu cuenta está lista" if welcome else "RisQit: tu cuenta fue aprobada"
    what = "quedó creada" if welcome else "fue aprobada"
    signin_text, signin_html = _signin_lines(user)
    text = (
        f"Hola, {name}:\n\n"
        f"Tu cuenta de RisQit {what} con el perfil {profile_name}.\n\n"
        f"Tu usuario es: {user.username}\n\n"
        f"{signin_text}\n{link}\n\n" + FOOTER
    )
    html = _layout(
        f"""<p style="margin:0 0 12px">Hola, {_esc(name)}:</p>
<p style="margin:0 0 16px">Tu cuenta {what} con el perfil
<strong>{_esc(profile_name)}</strong>.</p>
<p style="margin:0 0 6px;color:#464c6e;font-size:13px">Tu usuario</p>
<p style="margin:0 0 20px;font:700 24px/1.2 'Courier New',monospace;color:#0b1024">
{_esc(user.username)}</p>
<p style="margin:0 0 20px">{signin_html}</p>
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
