#!/usr/bin/env bash
# D-006: foxglove_bridge vs rosbridge (CBOR and JSON) with 6 drones and the dashboard feed.
# One fresh swarm per bridge; a Node client subscribes to every dashboard topic for 30 s.
#   tools/bridge_compare.sh [drones] [seconds]   -> logs/bridge/<ts>/bridge.json
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
N="${1:-6}"; S="${2:-30}"
OUT="$REPO/logs/bridge/$(date +%Y%m%d-%H%M%S)"; mkdir -p "$OUT"; ln -sfn "$OUT" "$REPO/logs/bridge/latest"
for mode in ${MODES:-foxglove rosbridge-cbor rosbridge-json}; do
  b=foxglove; [ "$mode" != foxglove ] && b=rosbridge
  echo "== $mode"
  DASH_BRIDGE=$b bash "$REPO/tools/swarm.sh" --drones "$N" --headless --feed \
    --then "source ~/.nvm/nvm.sh >/dev/null; cd $REPO/dashboard && node scripts/bridge_compare.mjs $mode $S $N" \
    > "$OUT/$mode.log" 2>&1
  grep -m1 '^BRIDGE ' "$OUT/$mode.log" | sed 's/^BRIDGE //' > "$OUT/$mode.json" || echo "   no result"
  cat "$OUT/$mode.json"
done
