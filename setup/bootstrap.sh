#!/usr/bin/env bash
# =============================================================================
# swarmsim bootstrap: every sudo / apt / system setting for ALL eight phases.
#
# Run ONCE inside WSL2 Ubuntu 24.04, from the repo root (which must live under ~,
# never under /mnt/c):
#
#     ./setup/bootstrap.sh
#
# It asks for your sudo password once at the start. It is safe to re-run: every
# step checks whether it is already done. Full output goes to
# logs/bootstrap-<timestamp>.log; the screen shows one line per step.
#
# Versions come from docs/VERSIONS.md. Change them there AND here together.
# =============================================================================
set -Eeuo pipefail

# ---- pinned versions (see docs/VERSIONS.md) ---------------------------------
PX4_TAG="v1.18.0"
PX4_MSGS_TAG="v1.18.0"
XRCE_AGENT_TAG="v2.4.3"
ROS_DISTRO_PIN="jazzy"
UBUNTU_PIN="24.04"
NODE_MAJOR="24"            # Node.js LTS line for the Next.js dashboard
NVM_TAG="v0.40.8"          # nvm installer version (user space, no sudo)

# ---- paths -------------------------------------------------------------------
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXT="$REPO/external"
LOGDIR="$REPO/logs"
mkdir -p "$EXT" "$LOGDIR"
LOG="$LOGDIR/bootstrap-$(date +%Y%m%d-%H%M%S).log"
STEP=0

# ---- output helpers: short lines on screen, everything in the log -----------
say()  { printf '%s\n' "$*" | tee -a "$LOG"; }
step() { STEP=$((STEP+1)); printf '[%2d] %-58s ' "$STEP" "$1"; echo "=== [$STEP] $1" >>"$LOG"; }
ok()   { echo "ok${1:+  ($1)}"; echo "--- ok $*" >>"$LOG"; }
skip() { echo "skip ($1)"; echo "--- skip $*" >>"$LOG"; }
run()  { "$@" >>"$LOG" 2>&1; }
fail() {
  echo "FAILED"
  echo
  echo "Step $STEP failed. Last 15 lines of the log:"
  tail -n 15 "$LOG" | sed 's/^/    /'
  echo
  echo "Full log: $LOG"
  exit 1
}
trap fail ERR

apt_install() {
  run sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$@"
}
# For non-core packages: try all at once; if that fails, install one by one and
# remember any that are missing instead of aborting the whole bootstrap.
MISSING_PKGS=()
apt_install_soft() {
  if apt_install "$@"; then return 0; fi
  local p
  for p in "$@"; do apt_install "$p" || MISSING_PKGS+=("$p"); done
}

say "swarmsim bootstrap  ·  repo: $REPO"
say "full log: $LOG"
say ""

# =============================================================================
# 0. Preconditions
# =============================================================================
step "Check Ubuntu $UBUNTU_PIN under WSL2"
. /etc/os-release
[[ "$VERSION_ID" == "$UBUNTU_PIN" ]] || { echo "This is Ubuntu $VERSION_ID; need $UBUNTU_PIN" >>"$LOG"; false; }
grep -qi microsoft /proc/version || echo "WARNING: not WSL; continuing anyway" >>"$LOG"
ok "$PRETTY_NAME"

step "Check repo is inside the Linux filesystem"
case "$REPO" in /mnt/*) echo "Repo is under $REPO; move it to ~ (builds are far slower on /mnt/c)" >>"$LOG"; false;; esac
[[ $EUID -ne 0 ]] || { echo "Run as your normal user, not root (the script uses sudo itself)" >>"$LOG"; false; }
ok

say "sudo password (asked once):"
sudo -v
# keep the sudo timestamp fresh while the script runs (builds take a while)
( while true; do sudo -n true; sleep 50; kill -0 "$$" 2>/dev/null || exit; done ) 2>/dev/null &

# =============================================================================
# 1. Base system
# =============================================================================
step "apt update + base packages"
run sudo apt-get update
apt_install software-properties-common curl wget ca-certificates gnupg lsb-release \
  build-essential cmake ninja-build git git-lfs pkg-config unzip zip jq bc locales \
  python3-pip python3-venv python3-dev \
  mesa-utils vulkan-tools x11-apps sysstat htop procps psmisc iproute2 \
  ffmpeg
ok

step "UTF-8 locale"
run sudo locale-gen en_US en_US.UTF-8
run sudo update-locale LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8
ok

step "Enable universe repository"
run sudo add-apt-repository -y universe
ok

# =============================================================================
# 2. ROS 2 Jazzy (official apt method, docs.ros.org Ubuntu-Install-Debs)
# =============================================================================
step "ROS 2 apt source (ros2-apt-source)"
if dpkg -s ros2-apt-source >/dev/null 2>&1; then
  skip "already installed"
else
  ROS_APT_SOURCE_VERSION=$(curl -s https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest \
    | grep -F "tag_name" | awk -F\" '{print $4}')
  [[ -n "$ROS_APT_SOURCE_VERSION" ]]
  run curl -L -o /tmp/ros2-apt-source.deb \
    "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${ROS_APT_SOURCE_VERSION}/ros2-apt-source_${ROS_APT_SOURCE_VERSION}.$(. /etc/os-release && echo "${UBUNTU_CODENAME:-${VERSION_CODENAME}}")_all.deb"
  run sudo dpkg -i /tmp/ros2-apt-source.deb
  ok "$ROS_APT_SOURCE_VERSION"
fi

step "ROS 2 $ROS_DISTRO_PIN desktop + dev tools (several minutes)"
run sudo apt-get update
apt_install ros-dev-tools "ros-$ROS_DISTRO_PIN-desktop"
ok

step "ROS 2 packages used by later phases"
# Phase 1-2: Gazebo bridge, sim time, bags.  Phase 2/6: both WebSocket bridges
# (we benchmark them before choosing, see DECISIONS.md D-006).  Phase 5: OctoMap,
# PCL.  Images: compressed transport for the dashboard camera feed.
R="ros-$ROS_DISTRO_PIN"
apt_install "$R-ros-gz"
apt_install_soft \
  "$R-foxglove-bridge" "$R-rosbridge-suite" \
  "$R-rosbag2-storage-mcap" "$R-rosbag2-transport" \
  "$R-octomap" "$R-octomap-msgs" "$R-octomap-server" "$R-octomap-ros" \
  "$R-pcl-ros" "$R-pcl-conversions" \
  "$R-image-transport-plugins" "$R-compressed-image-transport" "$R-cv-bridge" \
  "$R-tf2-ros" "$R-tf2-tools" "$R-tf-transformations" \
  "$R-geographic-msgs" "$R-rmw-cyclonedds-cpp" \
  "$R-launch-pytest" "$R-ament-lint-auto"
ok

step "rosdep init"
if [[ -f /etc/ros/rosdep/sources.list.d/20-default.list ]]; then skip "already initialised"
else run sudo rosdep init; ok; fi
run rosdep update --rosdistro "$ROS_DISTRO_PIN"

# =============================================================================
# 3. PX4 v1.18.0 source + PX4's own setup script (installs Gazebo Harmonic)
# =============================================================================
step "Clone PX4-Autopilot $PX4_TAG (recursive, several minutes)"
if [[ -d "$EXT/PX4-Autopilot/.git" ]]; then
  run git -C "$EXT/PX4-Autopilot" fetch --tags
  run git -C "$EXT/PX4-Autopilot" checkout "$PX4_TAG"
  run git -C "$EXT/PX4-Autopilot" submodule update --init --recursive
  ok "existing clone, checked out $PX4_TAG"
else
  run git clone --branch "$PX4_TAG" --recursive https://github.com/PX4/PX4-Autopilot.git "$EXT/PX4-Autopilot"
  ok
fi

step "PX4 ubuntu.sh --no-nuttx (Gazebo Harmonic, Python deps)"
# --no-nuttx: we only build SITL, so the ARM cross-compiler is not needed.
run bash "$EXT/PX4-Autopilot/Tools/setup/ubuntu.sh" --no-nuttx
ok

# =============================================================================
# 4. Micro XRCE-DDS Agent v2.4.3 (as PX4's ROS 2 guide instructs)
# =============================================================================
step "Micro XRCE-DDS Agent $XRCE_AGENT_TAG (build + install)"
if command -v MicroXRCEAgent >/dev/null 2>&1 && [[ -f "$EXT/.xrce_agent_$XRCE_AGENT_TAG" ]]; then
  skip "already installed"
else
  rm -rf "$EXT/Micro-XRCE-DDS-Agent"
  run git clone -b "$XRCE_AGENT_TAG" https://github.com/eProsima/Micro-XRCE-DDS-Agent.git "$EXT/Micro-XRCE-DDS-Agent"
  mkdir -p "$EXT/Micro-XRCE-DDS-Agent/build"
  # Build in a clean environment so ROS 2's own Fast DDS on the path cannot leak in.
  run env -i HOME="$HOME" PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    bash -c "cd '$EXT/Micro-XRCE-DDS-Agent/build' && cmake .. && make -j\$(nproc)"
  run sudo make -C "$EXT/Micro-XRCE-DDS-Agent/build" install
  run sudo ldconfig /usr/local/lib/
  touch "$EXT/.xrce_agent_$XRCE_AGENT_TAG"
  ok
fi

# =============================================================================
# 5. Geodata + analysis tools (Phase 3 terrain/buildings, Phase 7 metrics)
# =============================================================================
step "GDAL, PROJ and Python science packages"
apt_install_soft gdal-bin python3-gdal proj-bin python3-pyproj python3-rasterio \
  python3-shapely python3-numpy python3-scipy python3-pandas python3-matplotlib \
  python3-yaml python3-jsonschema python3-psutil python3-pytest
ok

# =============================================================================
# 6. System settings
# =============================================================================
step "DDS UDP buffer sizes (sysctl, for point clouds)"
# Larger socket buffers stop DDS dropping large LiDAR/camera samples on loopback.
sudo tee /etc/sysctl.d/60-swarmsim-dds.conf >/dev/null <<'EOF'
# swarmsim: larger UDP buffers for DDS (point clouds, images)
net.core.rmem_max=2147483647
net.core.rmem_default=8388608
net.core.wmem_max=2147483647
net.core.wmem_default=8388608
net.ipv4.ipfrag_time=3
net.ipv4.ipfrag_high_thresh=134217728
EOF
run sudo sysctl --system
ok

step "Check systemd is enabled in /etc/wsl.conf"
if grep -Eq '^\s*systemd\s*=\s*true' /etc/wsl.conf 2>/dev/null; then ok "enabled"
else
  # Ubuntu 24.04 on WSL normally ships with this; add it if missing.
  printf '\n[boot]\nsystemd=true\n' | sudo tee -a /etc/wsl.conf >/dev/null
  ok "added; takes effect after 'wsl --shutdown'"
fi

step "Git LFS (for the demo replay bag)"
run git lfs install
ok

# =============================================================================
# 7. Node.js for the dashboard (user space via nvm) + Playwright system libs
# =============================================================================
step "Node.js $NODE_MAJOR LTS via nvm"
export NVM_DIR="$HOME/.nvm"
if [[ ! -s "$NVM_DIR/nvm.sh" ]]; then
  run bash -c "curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/$NVM_TAG/install.sh | PROFILE=/dev/null bash"
fi
# shellcheck disable=SC1091
set +u   # nvm is not written for 'set -u'
. "$NVM_DIR/nvm.sh"
run nvm install "$NODE_MAJOR"
run nvm alias default "$NODE_MAJOR"
set -u
ok "$(node --version)"

step "Playwright Chromium + its system libraries (headless tests)"
# install-deps needs sudo (apt); the browser itself goes to ~/.cache.
run npx --yes playwright@latest install --with-deps chromium
ok

# =============================================================================
# 8. Shell environment
# =============================================================================
step "Add swarmsim env to ~/.bashrc"
LINE="[ -f \"$REPO/setup/env.sh\" ] && source \"$REPO/setup/env.sh\""
if grep -Fq "$REPO/setup/env.sh" "$HOME/.bashrc"; then skip "already present"
else printf '\n# swarmsim\n%s\n' "$LINE" >>"$HOME/.bashrc"; ok; fi

# record what was installed, for docs/STATE.md
{
  echo "bootstrap_completed: $(date -Iseconds)"
  echo "px4_tag: $PX4_TAG"
  echo "px4_msgs_tag: $PX4_MSGS_TAG"
  echo "xrce_agent_tag: $XRCE_AGENT_TAG"
  echo "ros_distro: $ROS_DISTRO_PIN"
  echo "ubuntu: $VERSION_ID"
} >"$REPO/setup/.bootstrap_done"

trap - ERR
say ""
if ((${#MISSING_PKGS[@]})); then
  say "NOTE: these optional packages could not be installed: ${MISSING_PKGS[*]}"
  say "      (the phases that need them will say so; nothing else is affected)"
fi
say "Bootstrap finished. Now run:   wsl --shutdown   (from Windows), reopen Ubuntu, then"
say "                               ./setup/verify_setup.sh"
