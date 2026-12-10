#!/usr/bin/env bash
# Phase 4 isolation test: with the swarm and its radio beacons running, no autonomy node may read
# another drone's topics. Runs the check twice: as is (must pass) and with a deliberately broken
# node added (bad_peeker in /drone_1 reading drone_2), which the check must catch.
#   tools/phase4_isolation.sh
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$REPO/logs/phase4/isolation_$(date +%Y%m%d_%H%M%S)"; mkdir -p "$OUT"
cat > "$OUT/run.sh" <<EOS
ros2 run swarmsim_env isolation_check 5 > "$OUT/clean.txt"; echo "clean exit \$?" >> "$OUT/clean.txt"
ros2 run swarmsim_autonomy bad_peeker --ros-args -r __ns:=/drone_1 & bp=\$!
sleep 3
ros2 run swarmsim_env isolation_check 5 > "$OUT/broken.txt"; echo "broken exit \$?" >> "$OUT/broken.txt"
kill \$bp; wait \$bp 2>/dev/null
EOS
"$REPO/tools/swarm.sh" --drones 3 --headless --env --then "bash '$OUT/run.sh'" 2>&1 | tee "$OUT/swarm.out"
c=$(tail -1 "$OUT/clean.txt"); b=$(tail -1 "$OUT/broken.txt")
echo "$c / $b"
[[ "$c" == "clean exit 0" && "$b" == "broken exit 1" ]] && echo "ISOLATION TEST PASS" || { echo "ISOLATION TEST FAIL"; exit 1; }
