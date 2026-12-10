#!/usr/bin/env bash
# Phase 4 failure support matrix: one drone, each failure injected while it hovers and judged by
# what is observed (swarmsim_env failure_matrix). Destructive cases (motor loss, IMU loss) get a
# run each. Results: logs/phase4/failures_<label>_<ts>/ (matrix_*.json, flight logs).
#   tools/phase4_failures.sh LABEL [SET ...]     LABEL e.g. stock | patched
#   sets: safe motor_gz motor_px4 gyro accel (default: all)
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LABEL="${1:?label (stock|patched)}"; shift
SETS=("$@"); ((${#SETS[@]})) || SETS=(safe motor_gz motor_px4 gyro accel)
OUT="$REPO/logs/phase4/failures_${LABEL}_$(date +%Y%m%d_%H%M%S)"; mkdir -p "$OUT"
"$REPO/tools/build_px4.sh" --check | tee "$OUT/patches.txt"
for s in "${SETS[@]}"; do
  case "$s" in safe) H=420 ;; *) H=60 ;; esac
  "$REPO/tools/swarm.sh" --drones 1 --headless --env --log --test hover --hover-s "$H" \
    --with "ros2 run swarmsim_env failure_matrix $s ${LABEL}_$s --ros-args -p use_sim_time:=true" 2>&1 | tee "$OUT/$s.out"
  d=$(ls -td "$REPO"/logs/swarm/*/ | head -1); ln -sfn "$d" "$OUT/$s"
done
grep -h '^MATRIX {' "$OUT"/*.out "$OUT"/*/with.log 2>/dev/null | sort -u > "$OUT/matrix.jsonl"
echo "results: $OUT/matrix.jsonl"
