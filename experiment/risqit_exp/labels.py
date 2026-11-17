"""Label correction table and family mapping for CIC-IDS2017 (MachineLearningCVE)."""

from __future__ import annotations

BENIGN = "Benigno"
ATTACK = "Ataque"

# Explicit correction table: raw label (after stripping spaces) -> corrected label.
# The web-attack labels carry U+FFFD (a replacement character left by a bad encoding
# in the original release) where an en dash used to be.
LABEL_FIXES: dict[str, str] = {
    "Web Attack � Brute Force": "Web Attack - Brute Force",
    "Web Attack � XSS": "Web Attack - XSS",
    "Web Attack � Sql Injection": "Web Attack - Sql Injection",
}

# Corrected label -> family. Order is fixed and used as the deterministic tie-break.
FAMILY_OF: dict[str, str] = {
    "BENIGN": BENIGN,
    "DoS Hulk": "DoS",
    "DoS GoldenEye": "DoS",
    "DoS slowloris": "DoS",
    "DoS Slowhttptest": "DoS",
    "DDoS": "DDoS",
    "PortScan": "PortScan",
    "FTP-Patator": "FuerzaBruta",
    "SSH-Patator": "FuerzaBruta",
    "Web Attack - Brute Force": "Web",
    "Web Attack - XSS": "Web",
    "Web Attack - Sql Injection": "Web",
    "Bot": "Botnet",
    "Infiltration": "Infiltracion",
    "Heartbleed": "Heartbleed",
}

ORIGINAL_LABELS: tuple[str, ...] = tuple(FAMILY_OF)
MULTICLASS_FAMILIES: tuple[str, ...] = ("DoS", "DDoS", "PortScan", "FuerzaBruta", "Web", "Botnet")
# Not used by either task (decided 17/11, supersedes P4): kept in the pool, never sampled,
# never evaluated. Both tasks use benign + the same 6 attack families.
EXCLUDED_FAMILIES: tuple[str, ...] = ("Infiltracion", "Heartbleed")
FAMILIES: tuple[str, ...] = (BENIGN, *MULTICLASS_FAMILIES, *EXCLUDED_FAMILIES)
MULTICLASS_CLASSES: tuple[str, ...] = (BENIGN, *MULTICLASS_FAMILIES)
BINARY_CLASSES: tuple[str, ...] = (BENIGN, ATTACK)


class UnknownLabelError(ValueError):
    pass


def correct_label(raw: str) -> str:
    label = raw.strip()
    label = LABEL_FIXES.get(label, label)
    if label not in FAMILY_OF:
        raise UnknownLabelError(f"Etiqueta desconocida en los CSV: {raw!r}")
    return label


def binary_label(family: str) -> str | None:
    """Excluded families (Infiltration, Heartbleed) have no task label."""
    if family in EXCLUDED_FAMILIES:
        return None
    return BENIGN if family == BENIGN else ATTACK


def multiclass_label(family: str) -> str | None:
    """Excluded families (Infiltration, Heartbleed) have no task label."""
    return family if family in MULTICLASS_CLASSES else None
