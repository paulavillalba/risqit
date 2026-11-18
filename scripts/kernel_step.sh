#!/usr/bin/env bash
# One step of the extended kernel grid, run detached (`make kernel-step STEP=B|imbalance`).
# Used after stage A was decided by hand (option 1, 18/11): stage B and the imbalance
# analysis run separately so results can be reported between them.
#   B         -> grid r = 1..4 for QSVC + SVM control, then the stopping-rule report (stage B)
#   imbalance -> complementary imbalance analysis (P27)
set -u
unset VIRTUAL_ENV
cd "$(dirname "$0")/.."
echo $$ > logs/grid.pid
EXP="uv run --project experiment python -m risqit_exp"
stamp() { echo "$(date -Iseconds) $*"; }
step="${1:?falta el paso: B o imbalance}"

case "$step" in
  B)
    rm -f logs/etapa_B.done logs/etapa_B.failed
    stamp "etapa B: r = 1..4, QSVC (simulado) y SVM clásico (control)"
    if ! $EXP grid --models qsvc svm; then
      stamp "etapa B con fallas: freno"; touch logs/etapa_B.failed; exit 1
    fi
    $EXP kernel-check --stage B || stamp "después de la etapa B la regla se excede: se informa como limitación"
    touch logs/etapa_B.done
    ;;
  imbalance)
    rm -f logs/desbalance.done logs/desbalance.failed
    stamp "análisis complementario de desbalance"
    if ! $EXP imbalance; then
      stamp "desbalance con fallas"; touch logs/desbalance.failed; exit 1
    fi
    touch logs/desbalance.done
    ;;
  *) echo "paso desconocido: $step"; exit 2 ;;
esac
stamp "fin del paso $step"
