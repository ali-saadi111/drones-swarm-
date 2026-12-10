#!/usr/bin/env bash
# Run alongside a hover test (tools/swarm.sh --dashboard --with ...): waits until the drones are
# up, then takes the dashboard screenshots + checks, then measures dashboard fps while the sim
# (and the sim measurement) run. Output: docs/screenshots/phase2/, $RUN_DIR/with.log
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source ~/.nvm/nvm.sh >/dev/null
sleep "${CAPTURE_DELAY_S:-40}"
cd "$REPO/dashboard"
node scripts/shots.mjs "${OUT_DIR:-$REPO/docs/screenshots/phase2}" http://localhost:3000/
MEASURE_S=20 EXTRA_CMD="cd $REPO/dashboard && node scripts/fps.mjs 20" bash "$REPO/tools/measure.sh" | cut -c1-400
grep -h '^FPS ' "$RUN_DIR/measure/extra.log"
