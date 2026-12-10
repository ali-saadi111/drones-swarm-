#!/usr/bin/env bash
# Checks what bootstrap.sh installed. No sudo. Prints one row per check
# (<= 100 columns) and writes details to logs/verify-<timestamp>.log.
# Exit code is the number of failed checks.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$REPO/logs"
LOG="$REPO/logs/verify-$(date +%Y%m%d-%H%M%S).log"
# shellcheck disable=SC1091
set +u   # ROS setup.bash and nvm are not written for set -u
source "$REPO/setup/env.sh" >/dev/null 2>&1 || true
set -u
FAILS=0

row() { printf '%-26s %-52s %s\n' "$1" "${2:0:52}" "$3"; }
check() {  # name, expected-text, command...
  local name="$1" want="$2"; shift 2
  local out; out="$("$@" 2>>"$LOG" | tee -a "$LOG" | head -n 1)"
  if [[ -n "$out" && "$out" == *"$want"* ]]; then row "$name" "$out" "PASS"
  else row "$name" "${out:-<nothing>}  (want: $want)" "FAIL"; FAILS=$((FAILS+1)); fi
}

printf '%-26s %-52s %s\n' "CHECK" "MEASURED" "RESULT"
printf '%.0s-' {1..86}; echo
check "Ubuntu"            "24.04"   bash -c '. /etc/os-release; echo "$VERSION_ID"'
check "Repo on Linux FS"  "$HOME"   bash -c "echo '$REPO'"
check "WSL kernel"        "WSL2"    bash -c 'uname -r | grep -o "WSL2" || uname -r'
check "nvidia-smi"        "3070"    bash -c 'nvidia-smi --query-gpu=name,driver_version --format=csv,noheader'
check "OpenGL renderer"   "D3D12"   bash -c 'glxinfo -B | grep -m1 "renderer string" | sed "s/.*: //"'
check "ROS 2"             "jazzy"   bash -c 'echo "${ROS_DISTRO:-missing}"'
check "Gazebo"            "8."      bash -c 'gz sim --versions'
check "ros_gz bridge"     "ros_gz_bridge" bash -c 'ros2 pkg list | grep -m1 ^ros_gz_bridge'
check "XRCE-DDS Agent"    "MicroXRCEAgent" bash -c 'command -v MicroXRCEAgent'
check "PX4 source tag"    "v1.18.0" bash -c "git -C '$REPO/external/PX4-Autopilot' describe --tags --exact-match"
check "Foxglove bridge"   "foxglove_bridge" bash -c 'ros2 pkg list | grep -m1 ^foxglove_bridge'
check "Node.js"           "v24"     bash -c 'node --version'
check "GDAL"              "GDAL"    bash -c 'gdalinfo --version'
check "Git LFS"           "git-lfs" bash -c 'git lfs version'
check "UDP rmem_max"      "2147483647" bash -c 'sysctl -n net.core.rmem_max'
check "CPU threads / RAM" ""        bash -c 'echo "$(nproc) threads, $(free -g | awk "/Mem:/{print \$2}") GB visible to WSL"'
printf '%.0s-' {1..86}; echo
echo "$FAILS failed. Full log: $LOG"
exit "$FAILS"
