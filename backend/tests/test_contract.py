"""The OpenAPI contract is frozen in docs/openapi.json (approved before increment 7)."""

import json
from pathlib import Path

from app.main import app

CONTRACT = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"


def test_code_matches_the_frozen_contract():
    frozen = json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert app.openapi() == frozen, (
        "La API cambió respecto de docs/openapi.json (contrato congelado). Si el cambio es "
        "deliberado: make openapi, revisar el diff y registrar el motivo."
    )
