#!/usr/bin/env bash
# Extended kernel grid (P25-P27), run detached by `make kernel-stages`:
#   stage A (r = 0, QSVC + SVM control) -> stopping rule -> stage B (r = 1..4, same models)
#   -> stopping-rule report -> complementary imbalance analysis.
# Stops after stage A if the rule fails (more than max_share of units at the new boundary,
# or any failure). Markers in logs/ record how far it got.
set -u
unset VIRTUAL_ENV  # the project venv is selected by uv, not by the calling shell
cd "$(dirname "$0")/.."
echo $$ > logs/grid.pid
EXP="uv run --project experiment python -m risqit_exp"
stamp() { echo "$(date -Iseconds) $*"; }

rm -f logs/etapa_A.done logs/etapa_A.stop logs/etapa_B.done logs/desbalance.done logs/kernel_stages.failed

stamp "etapa A: r = 0, QSVC (simulado) y SVM clásico (control)"
if ! $EXP grid --models qsvc svm --repetitions 1; then
  stamp "etapa A con fallas: freno"; touch logs/kernel_stages.failed; exit 1
fi
touch logs/etapa_A.done
$EXP kernel-check --stage A; rc=$?
if [ $rc -ne 0 ]; then
  stamp "regla de frenado después de la etapa A (código $rc): freno antes de la etapa B"
  touch logs/etapa_A.stop; exit $rc
fi

stamp "etapa B: r = 1..4, QSVC (simulado) y SVM clásico (control)"
if ! $EXP grid --models qsvc svm; then
  stamp "etapa B con fallas: freno"; touch logs/kernel_stages.failed; exit 1
fi
$EXP kernel-check --stage B || stamp "después de la etapa B la regla se excede: se informa como limitación"
touch logs/etapa_B.done

stamp "análisis complementario de desbalance"
if ! $EXP imbalance; then
  stamp "desbalance con fallas"; touch logs/kernel_stages.failed; exit 1
fi
touch logs/desbalance.done
stamp "fin de la cadena"
