"""Write the frozen API contract to docs/openapi.json (make openapi).

Once approved, the contract is frozen: tests/test_contract.py fails if the code drifts from it.
Changing it is a deliberate act: re-export, review the diff, and record why.
"""

import json
from pathlib import Path

from app.main import app

TARGET = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"

if __name__ == "__main__":
    TARGET.write_text(json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    print(f"Contrato exportado a {TARGET}")
