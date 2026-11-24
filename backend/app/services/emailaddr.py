"""User email address (contract 2.4.0): trimmed, lower-cased (so uniqueness is case-insensitive),
3–254 characters, one "@" and a dot in the domain; empty means "no email"."""

import re

MAX_LENGTH = 254
_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class EmailError(ValueError):
    pass


def normalize(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    if not cleaned:
        return None
    if len(cleaned) > MAX_LENGTH or not _PATTERN.match(cleaned):
        raise EmailError("El correo no es válido: tiene que tener la forma nombre@dominio.ext.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise EmailError("El correo no puede tener caracteres de control.")
    return cleaned
