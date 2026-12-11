# swarmsim: shared start/stop helpers for PX4 SITL + Gazebo + uXRCE-DDS + ros_gz bridges.
# Source this from a tool script. Every process is started in its own process group with
# setsid, its PGID recorded, and sim_cleanup kills every group plus any leftover by name, so
# a rerun never collides with a previous run (even one that crashed).
#
# Inputs (env): HEADLESS=1 to run Gazebo without its GUI; SIM_MODEL (default x500);
#               SIM_WORLD (default "default"); RUN_DIR (log directory, required).

REPO="${REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
set +u
# shellcheck disable=SC1091
source "$REPO/setup/env.sh" >/dev/null 2>&1
set -u
export GZ_IP=127.0.0.1                     # what PX4's own gz_* make targets set
PX4_BUILD="$PX4_DIR/build/px4_sitl_default"
SIM_MODEL="${SIM_MODEL:-x500}"
SIM_WORLD="${SIM_WORLD:-default}"
SIM_PGIDS=()

# Process patterns we own. Used for the leftover sweep before and after a run.
SIM_PATTERNS=(
  "$PX4_BUILD/bin/px4"
  "gz sim"
  "MicroXRCEAgent udp4 -p 8888"
  "ros_gz_bridge/parameter_bridge"
  "swarmsim_bringup/hover_test"
  "swarmsim_bringup/sensor_rates"
  "swarmsim_bringup/sensor_check"
  "swarmsim_bringup/dashboard_feed"
  "swarmsim_bringup/sim_control"
  "swarmsim_bringup/replay"
  "ros2 bag record"
  "lib/swarmsim_env/"
  "lib/swarmsim_autonomy/"
  "lib/swarmsim_gcs/"
  "octomap_server/octomap"
  "foxglove_bridge"
  "rosbridge_websocket"
  "rosapi_node"
  "next-server"
  "next start -H 0.0.0.0 -p 3000"
)

sim_log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*" | tee -a "$RUN_DIR/run.log"; }

# start <name> <command...>: own process group, output to $RUN_DIR/<name>.log
sim_start() {
  local name="$1"; shift
  setsid "$@" >"$RUN_DIR/$name.log" 2>&1 < /dev/null &
  local pid=$!
  disown "$pid" 2>/dev/null || true   # we kill it ourselves; no job-control noise
  SIM_PGIDS+=("$pid")
  echo "$pid" >"$RUN_DIR/$name.pid"
  sim_log "started $name (pgid $pid)"
}

sim_sweep() {   # kill anything matching our patterns (leftovers from any earlier run)
  local sig="$1" p found=0
  for p in "${SIM_PATTERNS[@]}"; do
    if pgrep -f -- "$p" >/dev/null 2>&1; then found=1; pkill "-$sig" -f -- "$p" 2>/dev/null || true; fi
  done
  return $((1 - found))
}

sim_cleanup() {
  local g i
  # the bag recorder first and alone (it must write its index); if it still did not, rebuild it
  if [ -f "$RUN_DIR/bag_record.pid" ]; then
    g=$(cat "$RUN_DIR/bag_record.pid")
    kill -INT -- "-$g" 2>/dev/null || true
    for i in $(seq 40); do kill -0 -- "-$g" 2>/dev/null || break; sleep 0.5; done
    kill -KILL -- "-$g" 2>/dev/null || true
    if [ -d "$RUN_DIR/bag" ] && [ ! -f "$RUN_DIR/bag/metadata.yaml" ]; then
      ros2 bag reindex -s mcap "$RUN_DIR/bag" >>"$RUN_DIR/bag_record.log" 2>&1 \
        && sim_log "bag index rebuilt (recorder did not write it)"
    fi
    rm -f "$RUN_DIR/bag_record.pid"
  fi
  for g in "${SIM_PGIDS[@]:-}"; do [ -n "$g" ] && kill -INT -- "-$g" 2>/dev/null || true; done
  # wait (max 15 s) for everything to exit on its own: the bag recorder needs a few seconds to
  # write its index, PX4 to close its log
  local i alive
  for i in $(seq 30); do
    alive=0
    for g in "${SIM_PGIDS[@]:-}"; do [ -n "$g" ] && kill -0 -- "-$g" 2>/dev/null && alive=1; done
    [ $alive = 0 ] && break
    sleep 0.5
  done
  for g in "${SIM_PGIDS[@]:-}"; do [ -n "$g" ] && kill -KILL -- "-$g" 2>/dev/null || true; done
  SIM_PGIDS=()
  sim_sweep INT || true; sleep 1
  sim_sweep KILL || true; sleep 1
  if sim_sweep 0; then sim_log "WARNING: processes still running after cleanup"; return 1; fi
  return 0
}

sim_preclean() {
  if sim_sweep 0; then
    sim_log "found leftover sim processes from an earlier run; stopping them"
    sim_cleanup
  fi
  # PX4 SITL keeps parameters and mission storage in its working directory between runs.
  # Remove them so every run starts from the airframe defaults.
  rm -f "$PX4_BUILD/rootfs/parameters.bson" "$PX4_BUILD/rootfs/parameters_backup.bson" \
        "$PX4_BUILD/rootfs/dataman"
}

sim_start_agent() {
  sim_start xrce_agent MicroXRCEAgent udp4 -p 8888
}

sim_start_px4() {   # PX4 starts gz sim (server, and GUI unless HEADLESS) itself
  local -a envs=(PX4_SIM_MODEL="gz_$SIM_MODEL" GZ_IP=127.0.0.1 PX4_GZ_WORLD="$SIM_WORLD")
  [ -n "${HEADLESS:-}" ] && envs+=(HEADLESS=1)
  # Models of our own (models/<name>) have no PX4 airframe file of their own: give the airframe.
  [ -n "${SIM_AUTOSTART:-}" ] && envs+=(PX4_SYS_AUTOSTART="$SIM_AUTOSTART")
  if [ -d "$REPO/models/$SIM_MODEL" ]; then
    # PX4 spawns from $PX4_GZ_MODELS (its own tree, git-ignored); link our model in.
    ln -sfn "$REPO/models/$SIM_MODEL" "$PX4_DIR/Tools/simulation/gz/models/$SIM_MODEL"
  fi
  sim_start px4 bash -c "cd '$PX4_BUILD/rootfs' && exec env ${envs[*]} '$PX4_BUILD/bin/px4' -d"
}

sim_wait_px4_ready() {   # [limit_s] [log name] [namespace]: wait for PX4's DDS client topics
  # "Ready for takeoff" is only printed with a ground station attached, so it is not used here.
  # The flight node itself still waits for a valid local position before doing anything.
  local t=0 limit="${1:-120}" log="$RUN_DIR/${2:-px4}.log" ns="${3:+$3/}"
  while (( t < limit )); do
    grep -q "created rt/${ns}fmu/out/vehicle_status_v4 data writer" "$log" 2>/dev/null \
      && { sim_log "${2:-px4} + uXRCE-DDS session up after ${t}s"; return 0; }
    grep -qE "ERROR \[init\]|Timed out waiting for Gazebo" "$log" 2>/dev/null && break
    sleep 1; t=$((t+1))
  done
  sim_log "${2:-px4} not ready after ${t}s; last lines:"; tail -n 15 "$log" | tee -a "$RUN_DIR/run.log"
  return 1
}

sim_px4_params() {   # [instance]: apply config/px4_sitl_params.txt through PX4's own param client
  local inst="${1:-0}" file="${2:-$REPO/config/px4_sitl_params.txt}" xml="$PX4_BUILD/parameters.xml" name value
  while read -r name value _; do
    [[ -z "$name" || "$name" == \#* ]] && continue
    if ! grep -q "<parameter [^>]*name=\"$name\"" "$xml"; then
      sim_log "ERROR: parameter $name is not in the v1.18.0 build's parameters.xml"; return 1
    fi
    (cd "$PX4_BUILD/rootfs" && "$PX4_BUILD/bin/px4-param" --instance "$inst" set "$name" "$value") \
      >>"$RUN_DIR/px4_params.log" 2>&1 || { sim_log "ERROR: could not set $name on instance $inst"; return 1; }
    sim_log "instance $inst: param $name = $value"
  done <"$file"
}

# Our ROS 2 Python nodes must not see ~/.local site-packages: PX4's setup put numpy 2.x there,
# which breaks Ubuntu's OpenCV / cv_bridge (built against numpy 1.x). See DECISIONS.md D-021.
export PYTHONNOUSERSITE=1

sim_start_bridge() {   # name, then parameter_bridge arguments
  local name="$1"; shift
  sim_start "$name" ros2 run ros_gz_bridge parameter_bridge "$@"
}
