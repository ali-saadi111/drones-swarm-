#!/usr/bin/env bash
# Phase 5 acceptance: the survey without and with a scripted failure, formation flight, report.
#   tools/phase5.sh [STEPS...]   steps: base fail formation report (default: all)
# Each run: 6 drones, lite sensors, survey mount (nadir camera, push-broom LiDAR), environment
# and radio on, flight log on, dashboard feed on. Results: logs/phase5/<step> -> run folders.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
OUT="$REPO/logs/phase5"; mkdir -p "$OUT"
N="${N:-6}"
STEPS=("$@"); [ ${#STEPS[@]} -eq 0 ] && STEPS=(base fail formation report)
run() {  # run NAME MISSION SCENARIO
  local name="$1" mission="$2" scen="$3"
  echo "=== $(date +%T) $name"
  tools/swarm.sh --drones "$N" --headless --env --log --feed --mount survey \
    --then "tools/phase5_mission.sh $mission $scen 900" | tee "$OUT/$name.out"
  local d; d=$(grep -o 'logs=[^ ]*' "$OUT/$name.out" | tail -1 | cut -d= -f2)
  [ -n "$d" ] && ln -sfn "$d" "$OUT/$name"
  echo "=== $(date +%T) $name done: $d"
}
for s in "${STEPS[@]}"; do
  case "$s" in
    base) run base autonomy/missions/survey_langnau.yaml - ;;
    fail) run fail autonomy/missions/survey_langnau.yaml scenarios/p5_failure.yaml ;;
    formation) run formation autonomy/missions/formation_langnau.yaml - ;;
    report) PYTHONNOUSERSITE=1 python3 tools/phase5_report.py "$OUT" ;;
  esac
done
