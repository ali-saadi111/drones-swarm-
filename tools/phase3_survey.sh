#!/usr/bin/env bash
# Phase 3 geo-reference check. For each detail level (full, lite):
#   1. calibrate: one drone at rest on PX4's flat world -> model origin height above the ground
#   2. survey: one drone on each survey point of the world (tools/swarm.sh --spawn survey),
#      PX4 GPS / EKF position vs Gazebo truth, Gazebo ground height vs swissALTI3D
# Writes logs/phase3/<ts>/survey_<detail>.json and prints SURVEY lines.
#   tools/phase3_survey.sh [--world langnau] [--details "full lite"]
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORLD=langnau; DETAILS="full lite"
while (($#)); do
  case "$1" in --world) WORLD="$2"; shift ;; --details) DETAILS="$2"; shift ;; *) echo "unknown $1"; exit 2 ;; esac
  shift
done
OUT="$REPO/logs/phase3/$(date +%Y%m%d-%H%M%S)"; mkdir -p "$OUT"; ln -sfn "$OUT" "$REPO/logs/phase3/latest"
export PYTHONNOUSERSITE=1
set +u; source /opt/ros/jazzy/setup.bash; source "$REPO/ros2_ws/install/setup.bash"; set -u
bash "$REPO/tools/swarm.sh" --world default --drones 1 --headless \
  --then "CALIBRATE=1 SWARM_JSON=\$RUN_DIR/swarm.json ros2 run swarmsim_bringup survey_check > $OUT/calibrate.log 2>&1" \
  > "$OUT/calibrate_swarm.log" 2>&1
REST=$(python3 -c "import json;print([json.loads(l[13:]) for l in open('$OUT/calibrate.log') if l.startswith('SURVEY_CHECK ')][0]['rest_offset_m'])") || { echo "calibration failed"; exit 1; }
echo "rest offset (model origin above flat ground): $REST m"
rc=0
for d in $DETAILS; do
  bash "$REPO/tools/swarm.sh" --world "$WORLD" --mode "$d" --drones 3 --headless --spawn survey \
    --then "REST_OFFSET=$REST SWARM_JSON=\$RUN_DIR/swarm.json ros2 run swarmsim_bringup survey_check > $OUT/survey_$d.log 2>&1" \
    > "$OUT/swarm_$d.log" 2>&1
  if grep -q '^SURVEY_CHECK {"world"' "$OUT/survey_$d.log"; then
    grep '^SURVEY_CHECK ' "$OUT/survey_$d.log" | cut -c14- > "$OUT/survey_$d.json"
    echo "SURVEY $d ok -> $OUT/survey_$d.json"
  else
    echo "SURVEY $d failed: $(tail -3 "$OUT/survey_$d.log")"; rc=1
  fi
done
exit $rc
