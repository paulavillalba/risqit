#!/usr/bin/env bash
# End-to-end suite (Playwright: Chromium, Firefox, Edge) against the real stack in a throwaway
# Compose project (risqit-e2e): its own database on tmpfs, no published ports, the real artifacts
# mounted read-only. Never touches the running app or its database. Usage: make e2e [ARGS=...]
set -euo pipefail
cd "$(dirname "$0")/.."

export E2E_ADMIN_USER=e2e-admin
E2E_ADMIN_PASSWORD="e2e-$(openssl rand -hex 12)"; export E2E_ADMIN_PASSWORD
DC=(docker compose -p risqit-e2e -f docker-compose.yml -f docker-compose.e2e.yml)
trap '"${DC[@]}" --profile e2e down -v --remove-orphans >/dev/null 2>&1 || true' EXIT

make -s testset  # the common test set (read-only mount of the api)
"${DC[@]}" up -d --build --wait db api worker trainer mailpit web
# The suite classifies through this stack: it must have loaded the 6 active models.
"${DC[@]}" exec -T api python -m app.cli selfcheck
printf '%s\n' "$E2E_ADMIN_PASSWORD" | "${DC[@]}" exec -T api \
  python -m app.cli create-admin --username "$E2E_ADMIN_USER" --nombres "Admin" --apellidos "Sintético E2E" --password-stdin
mkdir -p frontend/e2e/report frontend/e2e/test-results
"${DC[@]}" --profile e2e run --rm --build e2e npx playwright test "$@"
