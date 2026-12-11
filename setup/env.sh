# swarmsim shell environment. Sourced from ~/.bashrc by bootstrap.sh.
# Keep this file free of secrets: it is committed.

SWARMSIM_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export SWARMSIM_ROOT

# ROS 2 Jazzy, then our workspace overlay if it has been built.
[ -f /opt/ros/jazzy/setup.bash ] && source /opt/ros/jazzy/setup.bash
[ -f "$SWARMSIM_ROOT/ros2_ws/install/setup.bash" ] && source "$SWARMSIM_ROOT/ros2_ws/install/setup.bash"

# Keep ROS 2 discovery on this machine (Jazzy replacement for ROS_LOCALHOST_ONLY).
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-42}"
# Fast DDS on localhost only finds the first ~32 processes of a run by default; a full Phase 5 run
# has more (D-035). This profile keeps discovery on 127.0.0.1 and widens the range.
export FASTRTPS_DEFAULT_PROFILES_FILE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/config/fastdds_localhost.xml"

# WSLg GPU: ask Mesa's D3D12 driver for the NVIDIA adapter, not an integrated GPU.
# Phase 1 checks the result with:  glxinfo -B | grep -E "renderer|version"
export MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA
# Mesa 25 on WSL falls back to llvmpipe (CPU) unless the D3D12 driver is asked for.
export GALLIUM_DRIVER=d3d12

# PX4 + Gazebo: let Gazebo find our models and worlds next to PX4's own.
export PX4_DIR="$SWARMSIM_ROOT/external/PX4-Autopilot"
export GZ_SIM_RESOURCE_PATH="$SWARMSIM_ROOT/models:$SWARMSIM_ROOT/worlds/generated${GZ_SIM_RESOURCE_PATH:+:$GZ_SIM_RESOURCE_PATH}"

# Node.js (nvm, user space)
export NVM_DIR="$HOME/.nvm"
[ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh"
