#!/usr/bin/env bash
# RNF-05: a clean clone of the repository comes up with `docker compose up --build`.
# Clones origin (what is pushed) into a temporary directory, fills .env from .env.example with
# random secrets, generates the certificate, copies the artifacts (they are produced by the
# experiment and never versioned), brings the stack up under its own project name (risqit-rnf05:
# separate volumes, never the app's database), checks it and tears it down.
# Needs ports 80/443 free: stop the running app's web container first (docker stop risqit-web-1).
set -euo pipefail
cd "$(dirname "$0")/.."
SRC=$PWD
WORK=$(mktemp -d)
export COMPOSE_PROJECT_NAME=risqit-rnf05
cleanup() {
  (cd "$WORK/risqit" 2>/dev/null && docker compose down -v --remove-orphans >/dev/null 2>&1) || true
  rm -rf "$WORK"
}
trap cleanup EXIT

if (exec 3<>/dev/tcp/127.0.0.1/443) 2>/dev/null; then
  echo "El puerto 443 está ocupado (¿la aplicación está levantada?). Corré: docker stop risqit-web-1"; exit 1
fi

t0=$(date +%s)
git clone --quiet "$(git remote get-url origin)" "$WORK/risqit"
cd "$WORK/risqit"
echo "Clon limpio: $(git log --oneline -1)"
cp .env.example .env
rand() { openssl rand -hex 24; }
PGPASS=$(rand)
sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$PGPASS|; s|^DATABASE_URL=.*|DATABASE_URL=postgresql+psycopg://risqit:$PGPASS@db:5432/risqit|; s|^SESSION_SECRET=.*|SESSION_SECRET=$(rand)|; s|^PSEUDONYM_SECRET=.*|PSEUDONYM_SECRET=$(rand)|; s|^MAILPIT_UI_AUTH=.*|MAILPIT_UI_AUTH=risqit:$(rand)|" .env
./scripts/make_certs.sh
cp -r "$SRC/artifacts/." artifacts/
mkdir -p data/testset && cp "$SRC/data/processed/test.parquet" "$SRC/data/processed/schema.json" data/testset/

docker compose up --build -d --wait
ADMIN_PASS="rnf05-$(rand)"
printf '%s\n' "$ADMIN_PASS" | docker compose exec -T api python -m app.cli create-admin --username admin --password-stdin

JAR=$(mktemp)
curl -sk -o /dev/null -w "Health: %{http_code}\n" https://localhost/api/health
curl -sk -c "$JAR" -H "Origin: https://localhost" -H "Content-Type: application/json" \
  -d "{\"username\":\"admin\",\"password\":\"$ADMIN_PASS\"}" -o /dev/null -w "Login: %{http_code}\n" https://localhost/api/auth/login
echo "Modelos registrados: $(curl -sk -b "$JAR" https://localhost/api/models | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')"
echo "Modelos activos cargados: $(curl -sk -b "$JAR" https://localhost/api/config/active | python3 -c 'import json,sys; print(sum(a["loaded"] for a in json.load(sys.stdin)))')"
curl -sk -o /dev/null -w "SPA: %{http_code}\n" https://localhost/panel
curl -skI https://localhost/ | grep -iE "^(strict-transport|content-security|x-content-type)" | cut -c1-60
docker compose ps --format '{{.Service}}: {{.State}} {{.Health}}'
rm -f "$JAR"
echo "Duración total: $(( $(date +%s) - t0 )) s"
