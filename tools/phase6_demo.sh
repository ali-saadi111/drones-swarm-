#!/usr/bin/env bash
# Phase 6 demo: 6 drones wait on the ground (standby) with the full dashboard up. Plan the mission
# in the dashboard (N: draw an area or waypoints, pick drones, Assign and start), pause / resume /
# abort it there, inject weather and failures with S, pause the whole sim with Space.
# Open http://localhost:3000 on Windows. Stops by itself when every drone has landed (or after
# TIMEOUT seconds, default 1 h). DASH_RECORD=1 also records a bag for tools/replay.sh.
#   tools/phase6_demo.sh [SCENARIO_YAML]        (a scenario runs on sim time from launch)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
SCEN="${1:--}"
exec tools/swarm.sh --drones 6 --headless --env --log --dashboard --mount survey \
  --then "tools/phase5_mission.sh autonomy/missions/standby_langnau.yaml $SCEN ${TIMEOUT:-3600}"
