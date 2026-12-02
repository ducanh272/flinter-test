#!/usr/bin/env bash
# Benchmark the aggregator: default (parallel) run and --workers 1 (sequential).
#
# Usage: benchmarks/run.sh [input.csv]        (default: ad_data.csv)
#        RUNS=5 PYTHON=python3 benchmarks/run.sh ad_data.csv
#
# Elapsed time and peak RSS come from /usr/bin/time. The log is appended to
# benchmarks/<date>-<os>-<arch>.log; outputs go to a temporary directory.
set -euo pipefail

cd "$(dirname "$0")/.."

INPUT="${1:-ad_data.csv}"
RUNS="${RUNS:-3}"
PYTHON="${PYTHON:-$( [ -x .venv/bin/python ] && echo .venv/bin/python || echo python3 )}"
LOG="benchmarks/$(date +%Y-%m-%d)-$(uname -s | tr '[:upper:]' '[:lower:]')-$(uname -m).log"
OUT_DIR="$(mktemp -d)"
trap 'rm -rf "$OUT_DIR"' EXIT

case "$(uname -s)" in
  Darwin)
    TIME_FLAGS=(-l)
    CPU="$(sysctl -n machdep.cpu.brand_string) ($(sysctl -n hw.ncpu) logical CPUs)"
    ;;
  *)
    TIME_FLAGS=(-v)
    CPU="$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2- | sed 's/^ *//') ($(nproc) logical CPUs)"
    ;;
esac

{
  echo "=== Benchmark $(date '+%Y-%m-%d %H:%M:%S %z')"
  echo "commit:  $(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
  echo "system:  $(uname -srm)"
  echo "cpu:     $CPU"
  echo "python:  $("$PYTHON" --version 2>&1)"
  echo "input:   $INPUT ($(wc -c < "$INPUT" | tr -d ' ') bytes)"
  echo "runs:    $RUNS per mode"
} | tee -a "$LOG"

for mode in default sequential; do
  extra=()
  [ "$mode" = sequential ] && extra=(--workers 1)
  for run in $(seq 1 "$RUNS"); do
    echo | tee -a "$LOG"
    echo "--- $mode run $run: $PYTHON aggregator.py --input $INPUT --output <tmp> ${extra[*]:-}" | tee -a "$LOG"
    /usr/bin/time "${TIME_FLAGS[@]}" "$PYTHON" aggregator.py --input "$INPUT" --output "$OUT_DIR" "${extra[@]+"${extra[@]}"}" 2>&1 | tee -a "$LOG"
  done
done

echo | tee -a "$LOG"
echo "Log written to $LOG"
