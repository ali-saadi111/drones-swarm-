#!/usr/bin/env bash
# GNSS realism check: one drone hovers 300 s with the realistic GNSS model on (gps_noise) and the
# flight log records PX4's GPS fix next to Gazebo truth; tools/phase4_gnss_report.py compares them.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
OUT="$REPO/logs/phase4"; mkdir -p "$OUT"
tools/swarm.sh --drones 1 --headless --env --log --test hover --hover-s 300 \
  --with "sleep 5; ros2 run swarmsim_env inject drone_1 gps_noise ''" | tee "$OUT/gnss.out"
d=$(grep -o 'logs=[^ ]*' "$OUT/gnss.out" | tail -1 | cut -d= -f2)
[ -n "$d" ] && ln -sfn "$d" "$OUT/gnss" && PYTHONNOUSERSITE=1 python3 tools/phase4_gnss_report.py "$d"
