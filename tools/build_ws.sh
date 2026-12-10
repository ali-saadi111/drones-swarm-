#!/usr/bin/env bash
# Build the ROS 2 workspace. Clones px4_msgs at the pinned tag (docs/VERSIONS.md) if missing;
# it is not committed (see .gitignore), like PX4 itself under external/.
#
#   tools/build_ws.sh            # px4_msgs (first time) + our packages
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PX4_MSGS_TAG="v1.18.0"
cd "$REPO/ros2_ws"
if [ ! -d src/px4_msgs ]; then
  git clone --depth 1 --branch "$PX4_MSGS_TAG" https://github.com/PX4/px4_msgs.git src/px4_msgs
fi
tag="$(git -C src/px4_msgs describe --tags --exact-match 2>/dev/null || echo none)"
[ "$tag" = "$PX4_MSGS_TAG" ] || { echo "px4_msgs is at '$tag', expected $PX4_MSGS_TAG"; exit 1; }
set +u
# shellcheck disable=SC1091
source /opt/ros/jazzy/setup.bash
set -u
# px4_msgs: plain install (generated code; a build cannot switch to --symlink-install later).
colcon build --packages-select px4_msgs --cmake-args -DCMAKE_BUILD_TYPE=Release
# Our packages: symlinked, so Python edits take effect without a rebuild.
colcon build --symlink-install --base-paths src ../autonomy --packages-skip px4_msgs   # autonomy/ = your packages (Phase 5)
