"""Usernames are assigned by RisQit, not chosen (contract 4.0.0, RF-AUT-04, RF-USR-01).

The rule (decided 03/12/2026, `docs/decisiones-replanteo.md`):

1. first surname + initial of the first given name ("Paula" / "Villalba" -> "villalbap");
2. if taken, and there is a second given name, first surname + both initials ("villalbapd");
3. if still taken (or there is no second given name), the last candidate tried plus 2, 3, …
   ("villalbapd2", or "villalbap2").

Accents and spaces are removed and everything is lower case, so the result follows the username
rule (3 to 50 characters: lower-case letters, digits, dot, hyphen, underscore). With a compound
surname only the first one counts ("Villalba García" -> "villalba"), keeping the particles that
belong to it ("de la Fuente Pérez" -> "delafuente") and the part before a hyphen
("Pérez-Reverte" -> "perez").
"""

import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import User

USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,50}$")
FORMAT_ERROR = (
    "El nombre de usuario debe tener entre 3 y 50 caracteres: letras minúsculas, números, "
    "punto, guion o guion bajo."
)
TAKEN_ERROR = "Ese nombre de usuario ya está en uso."
# Lower-case particles that start a surname or separate given names ("María del Carmen").
PARTICLES = frozenset(
    {"de", "del", "la", "las", "los", "da", "das", "do", "dos", "di", "van", "von", "der", "den"}
)
FALLBACK = "usuario"
BASE_MAX = 46  # room for a numeric suffix within the 50 characters


def ascii_slug(value: str) -> str:
    """Lower case, without accents or anything outside a-z and 0-9 ("Núñez" -> "nunez")."""
    decomposed = unicodedata.normalize("NFKD", value.lower())
    return "".join(c for c in decomposed if c.isascii() and c.isalnum())


def first_surname(surnames: str) -> str:
    words = surnames.split()
    taken: list[str] = []
    for word in words:
        taken.append(word.split("-", 1)[0])
        if word.lower() not in PARTICLES:
            break
    return ascii_slug("".join(taken))


def initials(given_names: str) -> list[str]:
    """First letter of each given name, skipping particles ("María del Carmen" -> m, c)."""
    out = []
    for word in given_names.split():
        if word.lower() in PARTICLES:
            continue
        slug = ascii_slug(word)
        if slug:
            out.append(slug[0])
    return out


def candidates(given_names: str, surnames: str) -> list[str]:
    """The base candidates in order of preference (before numeric suffixes)."""
    surname = first_surname(surnames) or FALLBACK
    letters = initials(given_names)
    first = (surname + "".join(letters[:1]))[:BASE_MAX]
    out = [first]
    if len(letters) >= 2:
        out.append((surname + letters[0] + letters[1])[:BASE_MAX])
    return out


def is_taken(db: Session, username: str, *, exclude_id: int | None = None) -> bool:
    stmt = select(User.id).where(User.username == username)
    if exclude_id is not None:
        stmt = stmt.where(User.id != exclude_id)
    return db.execute(stmt).first() is not None


def suggest(db: Session, given_names: str, surnames: str, *, exclude_id: int | None = None) -> str:
    """The first free username for this person by the rule above."""
    bases = candidates(given_names, surnames)
    for base in bases:
        if len(base) >= 3 and not is_taken(db, base, exclude_id=exclude_id):
            return base
    last = bases[-1]
    n = 2
    while is_taken(db, f"{last}{n}", exclude_id=exclude_id) or len(f"{last}{n}") < 3:
        n += 1
    return f"{last}{n}"


def check(db: Session, username: str, *, exclude_id: int | None = None) -> str | None:
    """None if `username` can be assigned; otherwise the reason, in Spanish."""
    if not USERNAME_RE.match(username):
        return FORMAT_ERROR
    if is_taken(db, username, exclude_id=exclude_id):
        return TAKEN_ERROR
    return None
