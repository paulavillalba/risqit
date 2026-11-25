#!/usr/bin/env bash
# End-to-end smoke test on the REAL artifacts against a throwaway database (risqit_smoke),
# never the app's own database. Needs the stack up (db), data/processed/test.parquet and artifacts/.
set -euo pipefail
cd "$(dirname "$0")/.."

# The running app must have loaded its 6 active models (fails with each model's reason).
docker compose exec -T api python -m app.cli selfcheck

SMOKE_DIR=$(mktemp -d); export SMOKE_DIR; chmod 755 "$SMOKE_DIR"
# A real binary test flow (first DoS flow) and the same flow as a pasted CSV row with header.
eval "$(uv run --project experiment python - <<'PY'
import base64, json, pandas as pd
m = json.load(open("artifacts/rf-binary_n4000_p20-7ab35dc2/manifest.json"))
feats = m["data"]["features"]
t = pd.read_parquet("data/processed/test.parquet").set_index("flow_id")
fid = int(t[t["family"] == "DoS"].index[0])
row = ",".join(feats) + "\n" + ",".join(repr(float(v)) for v in t.loc[fid, feats])
print(f"export SMOKE_FLOW_ID={fid}")
import os
out = os.environ["SMOKE_DIR"]
sample = t[t.index != fid].sample(n=100, random_state=11)
sample[feats].to_csv(f"{out}/batch.csv", index=False, float_format="%.17g")
open(f"{out}/ids.txt", "w").write("\n".join(str(i) for i in sample.index))
print(f"export SMOKE_ROW_B64={base64.b64encode(row.encode()).decode()}")
PY
)"

PGU=$(grep '^POSTGRES_USER=' .env | cut -d= -f2)
PGP=$(grep '^POSTGRES_PASSWORD=' .env | cut -d= -f2-)
psql_admin() { docker compose exec -T db psql -U "$PGU" -d postgres -qc "$1"; }
psql_admin 'DROP DATABASE IF EXISTS risqit_smoke WITH (FORCE)'
psql_admin 'CREATE DATABASE risqit_smoke'
trap "psql_admin 'DROP DATABASE IF EXISTS risqit_smoke WITH (FORCE)'; rm -rf '$SMOKE_DIR'" EXIT

docker compose --profile test run --rm --no-deps -T \
  -e DATABASE_URL="postgresql+psycopg://$PGU:$PGP@db:5432/risqit_smoke" \
  -e SESSION_SECRET=smoke-only -e PSEUDONYM_SECRET=smoke-only -e PUBLIC_ORIGIN=https://localhost \
  -e SMOKE_FLOW_ID -e SMOKE_ROW_B64 -e ARTIFACTS_DIR=/artifacts -e RESULTS_DIR=/results \
  -v "$PWD/artifacts:/artifacts:ro" -v "$PWD/results:/results:ro" \
  -v "$PWD/backend/scripts:/srv/scripts:ro" -v "$SMOKE_DIR:/smoke:ro" \
  backend-test python scripts/smoke_real.py
