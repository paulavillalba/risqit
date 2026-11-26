#!/usr/bin/env bash
# Part of `make check` (after `make up`, a restart or a long idle period): every long-running
# service is running, its healthcheck (if any) reports healthy, and its restart policy is set.
# Also shows how many times Docker restarted each one (e.g. overnight).
set -uo pipefail
cd "$(dirname "$0")/.."

SERVICES=(db api worker trainer mailpit web)
failed=0
printf '  %-8s %-9s %-10s %-15s %s\n' servicio estado salud reinicio reinicios
for svc in "${SERVICES[@]}"; do
  id=$(docker compose ps -q "$svc" 2>/dev/null)
  if [ -z "$id" ]; then
    printf '  %-8s %s\n' "$svc" "NO EXISTE (¿make up?)"
    failed=1
    continue
  fi
  read -r state health policy restarts < <(docker inspect -f \
    '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}-{{end}} {{.HostConfig.RestartPolicy.Name}} {{.RestartCount}}' "$id")
  printf '  %-8s %-9s %-10s %-15s %s\n' "$svc" "$state" "$health" "$policy" "$restarts"
  if [ "$state" != running ] || { [ "$health" != healthy ] && [ "$health" != - ]; } \
    || [ "$policy" != unless-stopped ]; then
    failed=1
  fi
done
if [ "$failed" -ne 0 ]; then
  echo "Comprobación de servicios FALLIDA: hay servicios detenidos, no sanos o sin política de reinicio." >&2
  echo "Ver: docker compose ps -a && docker compose logs --tail=50 <servicio>" >&2
  exit 1
fi
echo "Servicios correctos: los 6 están en ejecución y sanos, con reinicio automático."
