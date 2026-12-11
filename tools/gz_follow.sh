#!/usr/bin/env bash
# Point the Gazebo window's camera at a drone and follow it (or go back to the free camera).
#   tools/gz_follow.sh K      follow drone_K
#   tools/gz_follow.sh off    stop following (the camera stays where it is)
set -uo pipefail
t="${1:?usage: tools/gz_follow.sh K|off}"
[ "$t" = off ] && t="" || t="drone_$t"
gz service -s /gui/follow --reqtype gz.msgs.StringMsg --reptype gz.msgs.Boolean --timeout 2000 --req "data: \"$t\""
[ -n "$t" ] && gz service -s /gui/follow/offset --reqtype gz.msgs.Vector3d --reptype gz.msgs.Boolean --timeout 2000 --req 'x: -12, y: 0, z: 6'
