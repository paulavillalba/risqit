"""Optional full name of a user (contract 2.3.0): trimmed, 1–100 characters, no control
characters; empty means "no full name"."""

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
