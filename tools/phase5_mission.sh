#!/usr/bin/env bash
# Runs inside tools/swarm.sh --then (the sim, env and radio are up): starts the reference autonomy
# (agent + mapper per drone), the ground station with octomap_server, and an optional scenario;
# waits for the mission to end; saves the map; stops everything it started.
#   phase5_mission.sh MISSION_YAML [SCENARIO_YAML|-] [TIMEOUT_S]
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MISSION="$(realpath "$1")"; SCEN="${2:--}"; TIMEOUT="${3:-900}"
: "${RUN_DIR:?run from tools/swarm.sh --then}"
N="${SWARM_N:?}"
SJ="$REPO/worlds/generated/swarm.json"
RES=$(python3 -c "import yaml,sys;print(yaml.safe_load(open(sys.argv[1])).get('mapping',{}).get('resolution_m',0.5))" "$MISSION")
MAXR=$(python3 -c "import yaml,sys;print(yaml.safe_load(open(sys.argv[1])).get('mapping',{}).get('max_range_m',90))" "$MISSION")
PIDS=()
cleanup() {
  for p in "${PIDS[@]}"; do kill -INT -- "-$p" 2>/dev/null; done
  sleep 4
  for p in "${PIDS[@]}"; do kill -KILL -- "-$p" 2>/dev/null; done
}
trap cleanup EXIT
bg() {  # bg NAME CMD...: own process group, log in RUN_DIR
  local name="$1"; shift
  setsid "$@" >"$RUN_DIR/$name.log" 2>&1 &
  PIDS+=("$!")
}
log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*" | tee -a "$RUN_DIR/run.log"; }

bg octomap ros2 run octomap_server octomap_server_node --ros-args -r __ns:=/gcs -r __node:=octomap_server \
  -p use_sim_time:=true -p resolution:="$RES" -p frame_id:=map -p sensor_model.max_range:="${MAXR%.*}.0" \
  -p latch:=false -r cloud_in:=/gcs/cloud_in -r /tf:=/gcs/tf -r /tf_static:=/gcs/tf_static
bg gcs ros2 run swarmsim_gcs ground_station --ros-args -r __ns:=/gcs -p use_sim_time:=true \
  -p mission:="$MISSION" -p drones:="$N"
for k in $(seq 1 "$N"); do
  # "camera x y z r p y|lidar x y z r p y" for mappers, empty for scouts
  mount=$(python3 -c "import sys,json;d=json.load(open(sys.argv[1]))['drones'][int(sys.argv[2])-1];m=d.get('mount',{});f=lambda e:' '.join(str(v) for v in e['xyz']+e['rpy_deg']);print(f(m['camera'])+'|'+f(m['lidar']) if d['role']=='mapper' and m else '')" "$SJ" "$k")
  bg "agent_$k" ros2 run swarmsim_autonomy agent --ros-args -r __ns:=/drone_$k -p use_sim_time:=true \
    -p mission:="$MISSION" -p drones:="$N"
  if [ -n "$mount" ]; then
    bg "mapper_$k" ros2 run swarmsim_autonomy mapper --ros-args -r __ns:=/drone_$k -p use_sim_time:=true \
      -p mission:="$MISSION" -p camera_mount:="'${mount%%|*}'" -p lidar_mount:="'${mount##*|}'" -p lidar_topic:=perception/lidar/points -p camera_topic:=perception/camera/image
  fi
done
log "autonomy up: $N agents, octomap ${RES} m"
bg load python3 "$REPO/tools/phase5_load.py" "$RUN_DIR"
if [ "$SCEN" != "-" ]; then
  bg scenario ros2 run swarmsim_env scenario "$(realpath "$SCEN")" --ros-args -p use_sim_time:=true
fi
# isolation check while everything flies
sleep 40
ros2 run swarmsim_env isolation_check 5 >"$RUN_DIR/isolation.log" 2>&1; log "isolation check exit $?"
t0=$(date +%s)
while :; do
  fin=0
  for k in $(seq 1 "$N"); do
    grep -qE '"ev": "(state [a-z]+ -> (landed|failed)|mission started without me)"' "$RUN_DIR/agent_$k.log" 2>/dev/null && fin=$((fin + 1))
  done
  [ "$fin" -ge "$N" ] && { log "all agents finished"; break; }
  [ $(( $(date +%s) - t0 )) -gt "$TIMEOUT" ] && { log "timeout after ${TIMEOUT}s ($fin/$N finished)"; break; }
  sleep 5
done
ros2 run octomap_server octomap_saver_node --ros-args -r __ns:=/gcs -p octomap_path:="$RUN_DIR/map.bt" \
  -r octomap_binary:=/gcs/octomap_binary >"$RUN_DIR/octomap_saver.log" 2>&1 &
sp=$!; sleep 15; kill "$sp" 2>/dev/null
log "map saved: $(ls -la "$RUN_DIR/map.bt" 2>/dev/null | awk '{print $5}') bytes"
