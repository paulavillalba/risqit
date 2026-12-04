"""Password policy and hashing (RF-AUT-01).

Policy: at least 12 characters, not in the local list of common passwords, not the username, and
no composition rules (NIST SP 800-63B-4, 2025, "Password Verifiers" item 5 and Appendix A). The
frontend shows the same checks live (frontend/src/components/password.tsx) with a copy of the list
in frontend/public/common-passwords.txt, which a Vitest test keeps identical.
Hashing: Argon2id with argon2-cffi's defaults (RFC 9106 low-memory profile).
"""

from functools import lru_cache
from importlib import resources

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_LENGTH = 12
MAX_LENGTH = 128  # bounds the hashing cost of a single request

_hasher = PasswordHasher()  # Argon2id
# Verified when the username does not exist, so both paths cost one Argon2 verification.
_DUMMY_HASH = _hasher.hash("risqit-dummy-password-for-timing")


class PasswordPolicyError(ValueError):
    """Raised with a Spanish message suitable for the user."""


@lru_cache
def common_passwords() -> frozenset[str]:
    text = resources.files("app.security").joinpath("common_passwords.txt").read_text("utf-8")
    return frozenset(
        line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")
    )


def check_policy(password: str, username: str | None = None, *, own: bool = False) -> None:
    """`own`: the person sets their own password (the message says "tu nombre de usuario", and
    frontend/src/components/password.tsx recognizes it to show it next to the field)."""
    if len(password) < MIN_LENGTH:
        raise PasswordPolicyError(f"La contraseña debe tener al menos {MIN_LENGTH} caracteres.")
    if len(password) > MAX_LENGTH:
        raise PasswordPolicyError(f"La contraseña no puede superar los {MAX_LENGTH} caracteres.")
    lowered = password.lower()
    if lowered in common_passwords():
        raise PasswordPolicyError("Esa contraseña es demasiado común. Elegí otra.")
    if username and lowered == username.lower():
        whose = "a tu" if own else "al"
        raise PasswordPolicyError(f"La contraseña no puede ser igual {whose} nombre de usuario.")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-work verification; a missing hash still runs one Argon2 verification."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)
