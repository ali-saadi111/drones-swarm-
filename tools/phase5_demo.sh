#!/usr/bin/env bash
# Phase 5 demo: 6 drones split the survey area, the map grows on the dashboard, drone 3 loses a
# motor and drone 5 is sent home on low battery, the others cover their lanes.
# Open http://localhost:3000 on Windows. SHOTS=1 also saves dashboard screenshots to
# docs/screenshots/phase5_demo_{split,cover}.jpg at 150 s and 330 s of the mission.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
MISSION="tools/phase5_mission.sh autonomy/missions/survey_langnau.yaml scenarios/p5_failure.yaml 900"
if [ "${SHOTS:-0}" = 1 ]; then
  SHOT="source ~/.nvm/nvm.sh >/dev/null; cd dashboard; sleep 150; node scripts/shot1.mjs ../docs/screenshots/phase5_demo_split.jpg; sleep 180; node scripts/shot1.mjs ../docs/screenshots/phase5_demo_cover.jpg"
  MISSION="( $SHOT ) > \"\$RUN_DIR/shots.log\" 2>&1 & $MISSION; wait"
fi
exec tools/swarm.sh --drones 6 --headless --env --log --dashboard --mount survey --then "$MISSION"
