#!/usr/bin/env bash
# Phase 3 pictures, run alongside a hover test (tools/swarm.sh --dashboard --with ...):
# Gazebo GUI views of the world, then the dashboard screenshots + checks into docs/screenshots/phase3.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$REPO/docs/screenshots/phase3"
L=$(python3 -c "import json;s=json.load(open('$RUN_DIR/swarm.json'));p=[d['pose'] for d in s['drones']];print(sum(q[0] for q in p)/len(p), sum(q[1] for q in p)/len(p))")
read -r LX LY <<<"$L"
SWARM_MODE=$(python3 -c "import json;print(json.load(open('$RUN_DIR/swarm.json'))['mode'])")
c() { python3 -c "print(','.join(str(round(v,1)) for v in ($1)))"; }
SHOTS="gz_${SWARM_MODE}_overview_from_south:$(c "-450,-1250,520"):$(c "0,0,0")
gz_${SWARM_MODE}_town_edge:$(c "$LX-170,$LY-230,85"):$(c "$LX+40,$LY+120,0")
gz_${SWARM_MODE}_drones_hovering:$(c "$LX-9,$LY-12,7"):$(c "$LX,$LY,4.5")" \
  OUT_DIR="$OUT" SHOT_WAIT_S="${SHOT_WAIT_S:-14}" bash "$REPO/tools/gz_shots.sh"
if [ "${DASH_SHOTS:-1}" = 1 ]; then
  OUT_DIR="$OUT" CAPTURE_DELAY_S=5 bash "$REPO/tools/dash_capture.sh"
fi
