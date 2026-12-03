"""Names of a user. Since contract 4.0.0 (migration 0011) given names and surnames are stored
separately and both are required; `normalize` (one optional full name) is kept for display text."""

import unicodedata

MAX_LENGTH = 100


class FullNameError(ValueError):
    pass


def normalize(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.split())  # trims and collapses inner whitespace
    if not cleaned:
        return None
    if len(cleaned) > MAX_LENGTH:
        raise FullNameError(f"El nombre completo puede tener hasta {MAX_LENGTH} caracteres.")
    if any(unicodedata.category(ch).startswith("C") for ch in cleaned):
        raise FullNameError("El nombre completo no puede tener caracteres de control.")
    return cleaned


# --- Contract 4.0.0: given names and surnames, both required --------------------------------


def normalize_part(value: str | None, label: str) -> str:
    """Given names or surnames (`label`: "nombre" / "apellido"): required, trimmed, inner
    whitespace collapsed, 1–100 characters, no control characters."""
    cleaned = " ".join((value or "").split())
    if not cleaned:
        raise FullNameError(f"El {label} es obligatorio.")
    if len(cleaned) > MAX_LENGTH:
        raise FullNameError(f"El {label} puede tener hasta {MAX_LENGTH} caracteres.")
    if any(unicodedata.category(ch).startswith("C") for ch in cleaned):
        raise FullNameError(f"El {label} no puede tener caracteres de control.")
    return cleaned


def normalize_names(given_names: str | None, surnames: str | None) -> tuple[str, str]:
    return normalize_part(given_names, "nombre"), normalize_part(surnames, "apellido")
