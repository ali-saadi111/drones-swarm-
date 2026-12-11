#!/usr/bin/env bash
# Replay a recorded run in the dashboard (DECISIONS D-036): the replay node plays the bag on the
# original topics, the same WebSocket bridge serves it, the production dashboard shows it with a
# Replay tag and a scrubbable timeline. No simulator runs. Ctrl-C (or --for S) stops everything.
#   tools/replay.sh BAG_DIR [--rate X] [--for SECONDS] [--no-dashboard] [--paused]
# Record a bag with: DASH_RECORD=1 tools/swarm.sh ... --feed   (writes $RUN_DIR/bag)
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BAG="$(realpath "${1:?usage: tools/replay.sh BAG_DIR [--rate X] [--for S] [--no-dashboard] [--paused]}")"; shift
RATE=1.0; FOR=0; DASH=1; AUTOPLAY=true
while [ $# -gt 0 ]; do
  case "$1" in
    --rate) RATE="$2"; shift ;;
    --for) FOR="$2"; shift ;;
    --no-dashboard) DASH=0 ;;
    --paused) AUTOPLAY=false ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac; shift
done
export RUN_DIR="$REPO/logs/replay/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$RUN_DIR"
# shellcheck source=sim_common.sh
source "$REPO/tools/sim_common.sh"
sim_preclean
trap 'sim_cleanup; exit 0' INT TERM
trap 'sim_cleanup' EXIT
sim_start replay ros2 run swarmsim_bringup replay --ros-args -p bag:="$BAG" -p rate:="$RATE" -p autoplay:=$AUTOPLAY
sim_start ws_bridge ros2 run foxglove_bridge foxglove_bridge --ros-args -p port:=8765 -p address:=0.0.0.0 \
  -p "topic_whitelist:=['^/swarm/.*','^/dash/.*','^/gcs/map_preview$','^/gcs/coverage$','^/gcs/events$','^/replay/state$']" \
  -p "client_topic_whitelist:=['^/replay/control$']" -p send_buffer_limit:=10000000
if [ "$DASH" = 1 ]; then
  [ -f "$REPO/dashboard/.next/BUILD_ID" ] || { sim_log "dashboard not built: (cd dashboard && npm run build)"; exit 1; }
  sim_start dashboard bash -c "source ~/.nvm/nvm.sh >/dev/null; cd '$REPO/dashboard' && exec npx next start -H 0.0.0.0 -p 3000"
  t=0; until curl -fs -o /dev/null http://localhost:3000; do t=$((t+1)); ((t > 60)) && { sim_log "dashboard did not start"; exit 1; }; sleep 1; done
  sim_log "dashboard: http://localhost:3000 (replay of $(basename "$(dirname "$BAG")"))"
fi
# sleep in the background and wait: bash runs the INT/TERM trap only between commands
if [ "$FOR" -gt 0 ]; then sleep "$FOR" & else sleep infinity & fi
wait $!
