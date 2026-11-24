"""Data governance (Ley 25.326, protección de datos personales): detect columns that look like
personal data or identifiers, by name and by value patterns, and pseudonymize on request.

Detected columns are excluded by default; the raw upload is never persisted, so they only ever
reach disk if the user asks to pseudonymize them (HMAC-SHA256 with a server secret), and even
then they are never model attributes.
"""

import hashlib
import hmac
import ipaddress
import re
from collections.abc import Iterable

SAMPLE = 200
VALUE_SHARE = 0.5  # a column is flagged if at least half of its sampled values match

KINDS = {
    "ip": "dirección IP",
    "mac": "dirección MAC",
    "email": "correo electrónico",
    "host_url": "nombre de host o URL",
    "usuario": "nombre de usuario",
    "identificador": "identificador o marca de tiempo",
}

_NAME_RULES: list[tuple[str, re.Pattern]] = [
    (
        "ip",
        re.compile(
            r"(^|_)(src|dst|source|destination|origen|destino|client|server)?_?ip"
            r"(v[46])?(_|$)|(^|_)ip_?(addr|address|direccion)"
        ),
    ),
    ("mac", re.compile(r"(^|_)mac(_|$)|mac_?(addr|address)")),
    ("email", re.compile(r"e_?mail|correo")),
    ("host_url", re.compile(r"host|url|uri|domain|dominio|fqdn")),
    ("usuario", re.compile(r"(^|_)(user|usuario|username|login|account|cuenta)(_|$|name)")),
    (
        "identificador",
        re.compile(
            r"(^|_)id(_|$)|_id$|^id_|flow_?id|uuid|guid|timestamp|"
            r"(^|_)(fecha|date|time|hora)(_|$)"
        ),
    ),
]
_MAC = re.compile(r"^([0-9a-f]{2}[:-]){5}[0-9a-f]{2}$", re.I)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)
_URL = re.compile(r"^[a-z][a-z0-9+.-]*://\S+$", re.I)
_HOST = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", re.I)


# Port columns (by name): src_port, dst_port, sport, dport, "Destination Port", puerto_origen...
# Not personal data, but a shortcut the experiment also removed (Destination Port; Engelen et
# al., 2021; Arp et al., 2022): the port identifies the service, not the behavior.
_PORT = re.compile(
    r"(^|_)(s|d|src|dst|source|dest|destination|origen|destino|l4_src|l4_dst)?_?"
    r"(port|puerto)s?(_|$)|(^|_)(puerto|port)_?(origen|destino|src|dst)(_|$)"
)
PORT_REASON = (
    "Atajo: identifica el servicio, no el comportamiento (Engelen et al., 2021; Arp et al., 2022)."
)
PORT_KEPT_REASON = (
    "Atajo: identifica el servicio, no el comportamiento. Incluida como atributo a pedido del "
    "analista (por defecto se excluye)."
)


def is_port(name: str) -> bool:
    """True if the column name looks like a transport-layer port."""
    return bool(_PORT.search(_normalize(name)))


def _normalize(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def _value_kind(value: str) -> str | None:
    if _is_ip(value):
        return "ip"
    if _MAC.match(value):
        return "mac"
    if _EMAIL.match(value):
        return "email"
    if _URL.match(value) or _HOST.match(value):
        return "host_url"
    return None


def detect(name: str, values: Iterable[str]) -> str | None:
    """Kind of personal data / identifier the column looks like, or None."""
    normalized = _normalize(name)
    for kind, pattern in _NAME_RULES:
        if pattern.search(normalized):
            return kind
    sample = [v.strip() for v in values if v and v.strip()][:SAMPLE]
    if not sample:
        return None
    kinds = [_value_kind(v) for v in sample]
    for kind in ("ip", "mac", "email", "host_url"):
        if kinds.count(kind) >= VALUE_SHARE * len(sample):
            return kind
    return None


def pseudonymize(secret: str, column: str, value: str) -> str:
    """Stable pseudonym: HMAC-SHA256(secret, column + value), shortened. Not reversible without
    the secret; the same value in the same column always maps to the same pseudonym."""
    digest = hmac.new(secret.encode(), f"{column}\x1f{value}".encode(), hashlib.sha256)
    return "seud_" + digest.hexdigest()[:20]
