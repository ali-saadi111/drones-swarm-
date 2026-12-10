#!/usr/bin/env bash
# Build PX4 SITL with swarmsim's patches (patches/px4/*.patch, applied in order, idempotent) and
# swarmsim's own Gazebo plugins (sim/gz_plugins -> build/gz_plugins).
#   tools/build_px4.sh            # apply patches if needed, build px4_sitl_default + our plugins
#   tools/build_px4.sh --check    # only report which patches are applied
# The patches are labelled in the PX4 source ("swarmsim patch") and listed in docs/DECISIONS.md D-029.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PX4="$REPO/external/PX4-Autopilot"
for p in "$REPO"/patches/px4/*.patch; do
  [ -e "$p" ] || continue
  if git -C "$PX4" apply --reverse --check "$p" 2>/dev/null; then
    echo "patch applied:     $(basename "$p")"
  elif git -C "$PX4" apply --check "$p" 2>/dev/null; then
    if [ "${1:-}" = --check ]; then echo "patch NOT applied: $(basename "$p")"; continue; fi
    git -C "$PX4" apply "$p"; echo "patch now applied: $(basename "$p")"
  else
    echo "patch does not apply cleanly: $(basename "$p") (PX4 tree changed?)"; exit 1
  fi
done
[ "${1:-}" = --check ] && exit 0
if pgrep -f "$PX4/build/px4_sitl_default/bin/px4" >/dev/null; then
  echo "PX4 SITL is running; stop the sim first (it would be replaced under it)"; exit 1
fi
(cd "$PX4" && make px4_sitl_default)
cmake -S "$REPO/sim/gz_plugins/swarm_effects" -B "$REPO/build/gz_plugins" -DCMAKE_BUILD_TYPE=Release >/dev/null
cmake --build "$REPO/build/gz_plugins" -j"$(nproc)"
echo "PX4 + swarmsim gz plugins built"
