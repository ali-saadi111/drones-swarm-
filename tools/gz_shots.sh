#!/usr/bin/env bash
# Gazebo GUI screenshots from set viewpoints (run via tools/swarm.sh --then, GUI on).
# Uses the GUI's own services: /gui/move_to/pose (camera) and /gui/screenshot (3D view only).
#   SHOTS="name:x,y,z:tx,ty,tz ..."  camera position and the point it looks at (local metres)
#   OUT_DIR (default docs/screenshots/phase3)   SHOT_WAIT_S (default 25) before the first shot
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OUT_DIR:-$REPO/docs/screenshots/phase3}"; mkdir -p "$OUT"
TMP=$(mktemp -d)
sleep "${SHOT_WAIT_S:-25}"
for spec in $SHOTS; do
  IFS=: read -r name pos tgt <<<"$spec"
  req=$(python3 - "$pos" "$tgt" <<'PY'
import sys, math
p = [float(v) for v in sys.argv[1].split(',')]; t = [float(v) for v in sys.argv[2].split(',')]
d = [t[i] - p[i] for i in range(3)]
yaw = math.atan2(d[1], d[0]); pitch = -math.atan2(d[2], math.hypot(d[0], d[1]))
cy, sy, cp, sp = math.cos(yaw / 2), math.sin(yaw / 2), math.cos(pitch / 2), math.sin(pitch / 2)
print(f'pose: {{position: {{x: {p[0]}, y: {p[1]}, z: {p[2]}}}, orientation: {{x: {-sy*sp}, y: {cy*sp}, z: {sy*cp}, w: {cy*cp}}}}}')
PY
)
  gz service -s /gui/move_to/pose --reqtype gz.msgs.GUICamera --reptype gz.msgs.Boolean --timeout 3000 --req "$req" >/dev/null
  sleep 6                                   # camera move animation + terrain/shadow update
  rm -f "$TMP"/*.png
  gz service -s /gui/screenshot --reqtype gz.msgs.StringMsg --reptype gz.msgs.Boolean --timeout 5000 --req "data: \"$TMP\"" >/dev/null
  sleep 2
  f=$(ls -t "$TMP"/*.png 2>/dev/null | head -1)
  if [ -n "$f" ]; then cp "$f" "$OUT/$name.png"; echo "SHOT $name -> $OUT/$name.png"; else echo "SHOT $name failed"; fi
done
rm -rf "$TMP"
