#!/usr/bin/env bash
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

WORKERS="${1:-8}"
VERSIONS=(0.68 0.70 0.72 0.74 0.75)

echo "============================================================"
echo "CAB-VA MinaCalc Version Comparison Standard Benchmark"
echo "Versions: ${VERSIONS[*]}"
echo "Workers:  ${WORKERS}"
echo "Started:  $(date '+%Y-%m-%d %H:%M:%S')"
echo "============================================================"

for v in "${VERSIONS[@]}"; do
  algo="minacalc-${v}"
  outdir="results_minacalc_${v}_standard"

  if [ -f "${outdir}/.std_done" ]; then
    echo "[skip] ${algo} already completed (${outdir})"
    continue
  fi

  echo ""
  echo "[run ] ${algo} -> ${outdir} (workers=${WORKERS}) | start $(date '+%H:%M:%S')"

  ./cab_run.sh run --algorithm "${algo}" --mode standard --workers "${WORKERS}" --output-dir "${outdir}"
  code=$?

  if [ $code -eq 0 ]; then
    touch "${outdir}/.std_done"
    echo "[done] ${algo} | exit=0 | end $(date '+%H:%M:%S')"
  else
    echo "[fail] ${algo} | exit=${code}"
    exit $code
  fi
done

echo ""
echo "============================================================"
echo "ALL MINACALC VERSIONS COMPLETED: $(date '+%Y-%m-%d %H:%M:%S')"
echo "============================================================"
