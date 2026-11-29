#!/usr/bin/env bash
# Recheck archived evidence without inference or running model-authored code.
set -euo pipefail
cd "$(dirname "$0")/.."
python="${PYTHON:-python3}"

case "${1:-}" in
  ""|--circuit) ;;
  *) printf 'Usage: %s [--circuit]\n' "$0" >&2; exit 2 ;;
esac
if [[ $# -gt 1 ]]; then
  printf 'Usage: %s [--circuit]\n' "$0" >&2
  exit 2
fi

"$python" -E -B -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Replay requires Python 3.10 or later.")'
if [[ "${1:-}" == --circuit ]]; then
  "$python" -E -B -c 'import pysat, z3' || {
    printf 'Install research/circuit_repair/requirements.txt in an isolated environment first.\n' >&2
    exit 1
  }
fi

./scripts/verify.sh --checksums-only
"$python" -E -B paper/generate_tables.py --check
"$python" -E -B research/audit_guides.py
"$python" -E -B scripts/audit_aggregates.py

if [[ "${1:-}" == --circuit ]]; then
  "$python" -E -B research/circuit_repair/audit.py
  "$python" -E -B research/circuit_repair/compare_rows.py --audit research/circuit_repair/multirow-trials.jsonl
  "$python" -E -B research/circuit_repair/compare_rows.py --combined --audit research/circuit_repair/multirow-combined.jsonl
fi
