#!/usr/bin/env bash
# Phase 4 wind check: the same single-drone hover twice, wind off (scenarios/wind_off.yaml) and on
# (scenarios/wind_on.yaml), then docs/phase4_wind.{md,png} from the flight logs.
#   tools/phase4_wind.sh [--mode lite|full]
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$REPO/logs/phase4/wind_$(date +%Y%m%d_%H%M%S)"; mkdir -p "$OUT"
for s in wind_off wind_on; do
  "$REPO/tools/swarm.sh" --drones 1 --headless --scenario "$s" "$@" 2>&1 | tee "$OUT/$s.out"
  d=$(ls -td "$REPO"/logs/swarm/*/ | head -1); ln -sfn "$d" "$OUT/$s"
done
PYTHONNOUSERSITE=1 python3 "$REPO/tools/phase4_wind_report.py" "$OUT/wind_off" "$OUT/wind_on" \
  --md "$REPO/docs/phase4_wind.md" --png "$REPO/docs/phase4_wind.png"
