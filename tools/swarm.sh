#!/usr/bin/env bash
# Launch the swarm defined by config/swarm.yaml: one Gazebo world, N PX4 SITL instances (each its
# own process, -i k-1, DDS namespace /drone_k, MAV_SYS_ID k), one uXRCE-DDS agent, ros_gz bridges
# for /clock and every drone's camera / LiDAR.
#
#   tools/swarm.sh [--drones N] [--mode lite|full] [--mappers all|M] [--headless]
#                  [--test hover] [--hover-s S] [--hold SECONDS] [--feed] [--dashboard]
#                  [--with CMD] [--then CMD] [--world W] [--spawn launch|survey]
#                  [--env] [--scenario FILE] [--log] [--mount default|survey] [--seed S]
#                  [--variation FILE] [--record] [--pad-spacing M]
#
#   --test hover   all drones take off together, hover 30 s, land; exits 0 only if all pass
#   --hold S       keep the sim up for S seconds (0 = until Ctrl-C), e.g. for the dashboard
#   --hover-s S    hover time for --test hover (default 30)
#   --feed         also start the dashboard feed + WebSocket bridge (tools/dashboard_feed.sh)
#   --dashboard    also serve the dashboard (production build, http://localhost:3000); implies --feed
#   --with CMD     run CMD (bash -c) alongside the hover test, started as the drones take off
#   --then CMD     run CMD (bash -c) once everything is up (after the test, if any); then stop
#   --env          weather / failures / battery / comms (Phase 4): env_manager (/swarm/inject),
#                  sensor_fx, battery_model, comms_relay, and a radio beacon on every drone
#   --scenario F   run scenarios/F(.yaml) during a hover test (implies --env, --test hover, --log;
#                  hover time from the file's flight.hover_s)
#   --mount M      payload mount set (config/sensors.yaml mounts): survey = nadir camera and
#                  push-broom LiDAR on the mappers (Phase 5 mapping)
#   --log          record every drone (flight_log: CSV per drone in the run's log directory)
#   --seed S       random seed for Gazebo (sensor noise) and sensor_fx; wind and radio seeds come
#                  from the scenario (tools/scenario_gen.py). Default: Gazebo's own, sensor_fx 11
#   --variation F  per-drone payload mass, sensor noise and battery capacity (tools/scenario_gen.py)
#   --record       record a ROS 2 bag of every topic except raw camera images and LiDAR clouds
#                  (RUN_DIR/bag; those two alone would be ~1 GB a minute); bags stay out of git
#
# Everything started is stopped on exit or Ctrl-C (tools/sim_common.sh). Logs: logs/swarm/<ts>/
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SEED=""; RECORD=""; CFG_ARGS=(); TEST=""; HOLD=""; FEED=""; THEN=""; WITH=""; DASH=""; HOVER_S=30; ENV=""; SCEN=""; FLOG=""
while (($#)); do
  case "$1" in
    --drones) CFG_ARGS+=(--drones "$2"); shift ;;
    --mode) CFG_ARGS+=(--mode "$2"); shift ;;
    --mappers) CFG_ARGS+=(--mappers "$2"); shift ;;
    --world) CFG_ARGS+=(--world "$2"); shift ;;
    --spawn) CFG_ARGS+=(--spawn "$2"); shift ;;
    --pad-spacing) CFG_ARGS+=(--pad-spacing "$2"); shift ;;
    --headless) export HEADLESS=1 ;;
    --test) TEST="$2"; shift ;;
    --hold) HOLD="$2"; shift ;;
    --feed) FEED=1 ;;
    --dashboard) FEED=1; DASH=1 ;;
    --hover-s) HOVER_S="$2"; shift ;;
    --with) WITH="$2"; shift ;;
    --then) THEN="$2"; shift ;;
    --env) ENV=1 ;;
    --mount) CFG_ARGS+=(--mount "$2"); shift ;;
    --scenario) SCEN="$2"; ENV=1; FLOG=1; TEST=hover; shift ;;
    --log) FLOG=1 ;;
    --seed) SEED="$2"; shift ;;
    --variation) CFG_ARGS+=(--variation "$(realpath "$2")"); shift ;;
    --record) RECORD=1 ;;
    -h|--help) sed -n 2,32p "$0"; exit 0 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac
  shift
done

if [ -n "$SCEN" ]; then
  [ -f "$SCEN" ] || SCEN="$REPO/scenarios/${SCEN%.yaml}.yaml"
  [ -f "$SCEN" ] || { echo "no scenario $SCEN"; exit 2; }
  HOVER_S=$(python3 -c "import yaml,sys; print(int(yaml.safe_load(open(sys.argv[1])).get('flight',{}).get('hover_s',$HOVER_S)))" "$SCEN")
fi
[ -n "$ENV" ] && export SWARM_EFFECTS=1
python3 "$REPO/tools/swarm_config.py" "${CFG_ARGS[@]}" || exit 1
# shellcheck disable=SC1091
source "$REPO/worlds/generated/swarm.env"

RUN_DIR="$REPO/logs/swarm/$(date +%Y%m%d-%H%M%S)-n${SWARM_N}-${SWARM_MODE}"
mkdir -p "$RUN_DIR"
ln -sfn "$RUN_DIR" "$REPO/logs/swarm/latest"
cp "$REPO/worlds/generated/swarm.json" "$RUN_DIR/"
# shellcheck source=sim_common.sh
source "$REPO/tools/sim_common.sh"
THEN_PID=""
trap 'sim_log "stopping"; [ -n "$THEN_PID" ] && kill -TERM "$THEN_PID" 2>/dev/null; sim_cleanup; exit 130' INT TERM
sim_log "=== swarm: $SWARM_N drones, mode $SWARM_MODE, mappers $SWARM_MAPPERS, headless=${HEADLESS:-0}"
sim_preclean
SWARM_WD="$PX4_BUILD/rootfs/swarm"
rm -rf "$SWARM_WD"            # per-instance PX4 state (params, dataman, logs) from earlier runs

# ---- Gazebo world (standalone: PX4 instances attach to it) -------------------------------------
set +u
# shellcheck disable=SC1091
source "$PX4_BUILD/rootfs/gz_env.sh"     # PX4's model/world/plugin paths and server config
set -u
export GZ_SIM_RESOURCE_PATH="$REPO/worlds/generated/models:$GZ_SIM_RESOURCE_PATH"
export GZ_SIM_SYSTEM_PLUGIN_PATH="$REPO/build/gz_plugins:$GZ_SIM_SYSTEM_PLUGIN_PATH"   # SwarmEffects (wind, thrust)
[ -f "$REPO/build/gz_plugins/libSwarmEffects.so" ] || sim_log "WARNING: SwarmEffects plugin not built (tools/build_px4.sh): no wind"
WORLD_SDF="${SWARM_WORLD_SDF:-$PX4_GZ_WORLDS/$SWARM_WORLD.sdf}"
# The world SDF's <spherical_coordinates> is the only geo-anchor (DECISIONS D-026): PX4's
# px4-rc.gzsim would move the world origin if these were set.
unset PX4_HOME_LAT PX4_HOME_LON PX4_HOME_ALT
[ -n "$SEED" ] && echo "$SEED" >"$RUN_DIR/seed"
sim_start gz_server gz sim --verbose=1 -r -s ${SEED:+--seed "$SEED"} "$WORLD_SDF"
[ -z "${HEADLESS:-}" ] && sim_start gz_gui gz sim -g --gui-config "${GZ_GUI_CONFIG:-$REPO/config/gz_gui.config}"  # demo: gz_gui_demo.config
t=0
until gz service -i --service "/world/$SWARM_WORLD/scene/info" 2>/dev/null | grep -q "Service providers"; do
  t=$((t+1)); if ((t > 60)); then sim_log "Gazebo world did not come up"; sim_cleanup; exit 1; fi; sleep 1
done
sim_log "world $SWARM_WORLD up after ${t}s"

# ---- spawn drones ---------------------------------------------------------------------------
for k in $(seq 1 "$SWARM_N"); do
  IFS=, read -r x y z <<<"${SWARM_POSES[$((k-1))]}"
  sdf="$REPO/worlds/generated/models/drone_$k/model.sdf"
  if ! gz service -s "/world/$SWARM_WORLD/create" --reqtype gz.msgs.EntityFactory \
       --reptype gz.msgs.Boolean --timeout 10000 \
       --req "sdf_filename: \"$sdf\", name: \"drone_$k\", allow_renaming: false, pose: {position: {x: $x, y: $y, z: $z}}" \
       2>>"$RUN_DIR/spawn.log" | grep -q "data: true"; then
    sim_log "could not spawn drone_$k"; sim_cleanup; exit 1
  fi
done
sim_log "spawned $SWARM_N drones"

# ---- PX4 instances --------------------------------------------------------------------------
sim_start_agent
for k in $(seq 1 "$SWARM_N"); do
  inst=$((k-1)); wd="$SWARM_WD/drone_$k"; mkdir -p "$wd"
  sim_start "px4_$k" bash -c "cd '$wd' && exec env PX4_SYS_AUTOSTART=4001 PX4_SIM_MODEL=gz_x500 \
    PX4_GZ_STANDALONE=1 PX4_GZ_WORLD='$SWARM_WORLD' PX4_GZ_MODEL_NAME=drone_$k \
    PX4_UXRCE_DDS_NS=drone_$k PX4_PARAM_SYS_FAILURE_EN=1 GZ_IP=127.0.0.1 \
    '$PX4_BUILD/bin/px4' -i $inst -d '$PX4_BUILD/etc'"
done
for k in $(seq 1 "$SWARM_N"); do
  sim_wait_px4_ready 120 "px4_$k" "drone_$k" && sim_px4_params $((k-1)) || { sim_cleanup; exit 1; }
  if [ -n "$ENV" ]; then sim_px4_params $((k-1)) "$REPO/config/px4_env_params.txt" || { sim_cleanup; exit 1; }; fi
done

sim_start_bridge bridges "${SWARM_BRIDGE_ARGS[@]}"
if [ -n "$FEED" ]; then
  # shellcheck source=dashboard_feed.sh
  source "$REPO/tools/dashboard_feed.sh"
  feed_start || { sim_cleanup; exit 1; }
fi
if [ -n "$DASH" ]; then
  if [ ! -f "$REPO/dashboard/.next/BUILD_ID" ]; then
    sim_log "dashboard not built yet: building (once)"
    (source ~/.nvm/nvm.sh >/dev/null; cd "$REPO/dashboard" && npm run build) >"$RUN_DIR/dashboard_build.log" 2>&1       || { sim_log "dashboard build failed, see dashboard_build.log"; sim_cleanup; exit 1; }
  fi
  sim_start dashboard bash -c "source ~/.nvm/nvm.sh >/dev/null; cd '$REPO/dashboard' && exec npx next start -H 0.0.0.0 -p 3000"
  t=0; until curl -sf -o /dev/null http://localhost:3000/; do
    t=$((t+1)); if ((t > 60)); then sim_log "dashboard did not start"; sim_cleanup; exit 1; fi; sleep 1; done
  sim_log "dashboard: http://localhost:3000 (from Windows too)"
fi
if [ -n "$ENV" ]; then
  sim_start env_manager env RUN_DIR="$RUN_DIR" ros2 run swarmsim_env env_manager --ros-args -p use_sim_time:=true
  sim_start sensor_fx env RUN_DIR="$RUN_DIR" ros2 run swarmsim_env sensor_fx --ros-args -p use_sim_time:=true ${SEED:+-p seed:=$SEED}
  sim_start battery_model env RUN_DIR="$RUN_DIR" ros2 run swarmsim_env battery_model --ros-args -p use_sim_time:=true
  sim_start comms_relay env RUN_DIR="$RUN_DIR" ros2 run swarmsim_env comms_relay --ros-args -p use_sim_time:=true
  for k in $(seq 1 "$SWARM_N"); do
    sim_start "beacon_$k" ros2 run swarmsim_autonomy beacon --ros-args -r __ns:=/drone_$k -p use_sim_time:=true
  done
  t=0; until ros2 service list 2>/dev/null | grep -q '^/swarm/inject$'; do
    t=$((t+1)); if ((t > 60)); then sim_log "env_manager did not come up"; sim_cleanup; exit 1; fi; sleep 1; done
  sim_log "environment up: /swarm/inject (ros2 run swarmsim_env inject <target> <action> [k=v ...])"
fi
if [ -n "$FLOG" ]; then
  sim_start flight_log env RUN_DIR="$RUN_DIR" ros2 run swarmsim_env flight_log --ros-args -p use_sim_time:=true -p out_dir:="$RUN_DIR"
fi
if [ -n "$RECORD" ]; then
  # everything but the raw sensor streams and the ground station's map re-publications (the
  # mappers' thinned scans, map/scan, are kept: the map can be rebuilt; the final map is map.bt)
  sim_start bag_record ros2 bag record -s mcap -o "$RUN_DIR/bag" -a \
    --exclude-regex '.*/(camera/image|lidar/points|perception/camera/image|perception/lidar/points)$|^/gcs/(cloud_in|occupied_cells_vis_array|free_cells_vis_array|octomap_binary|octomap_full|octomap_point_cloud_centers|projected_map)$'
fi
sim_log "swarm up"

rc=0
if [ "$TEST" = hover ]; then
  sim_log "hover test: all $SWARM_N drones take off together"
  pids=()
  for k in $(seq 1 "$SWARM_N"); do
    ros2 run swarmsim_bringup hover_test --ros-args -r __node:="hover_test_$k" \
      -p use_sim_time:=true -p ns:="drone_$k" -p sys_id:="$k" -p hover_s:="$HOVER_S".0       -p wall_timeout_s:=$((HOVER_S * 2 + 240)).0 \
      >"$RUN_DIR/hover_$k.log" 2>&1 &
    pids+=($!)
  done
  wpid=""
  if [ -n "$SCEN" ]; then
    WITH="ros2 run swarmsim_env scenario '$SCEN' --ros-args -p use_sim_time:=true${WITH:+; $WITH}"
  fi
  if [ -n "$WITH" ]; then
    RUN_DIR="$RUN_DIR" SWARM_N="$SWARM_N" bash -c "$WITH" >"$RUN_DIR/with.log" 2>&1 &
    wpid=$!
  fi
  pass=0
  for k in $(seq 1 "$SWARM_N"); do
    wait "${pids[$((k-1))]}" && pass=$((pass+1))
    echo "drone_$k $(grep -m1 '^HOVER_RESULT ' "$RUN_DIR/hover_$k.log" | sed 's/^HOVER_RESULT //')" \
      | tee -a "$RUN_DIR/summary.txt"
  done
  sim_log "hover: $pass/$SWARM_N passed"
  [ "$pass" -eq "$SWARM_N" ] || rc=1
  if [ -n "$wpid" ]; then wait "$wpid" || rc=1; sim_log "--with command finished (with.log)"; fi
fi
if [ -n "$THEN" ]; then
  sim_log "running: $THEN"
  # in the background + wait, so Ctrl-C / SIGTERM reach the trap at once (the trap stops it too)
  RUN_DIR="$RUN_DIR" SWARM_N="$SWARM_N" bash -c "$THEN" & THEN_PID=$!
  wait "$THEN_PID" || rc=1; THEN_PID=""
fi
if [ -n "$HOLD" ]; then
  # sleep in the background + wait, so Ctrl-C / SIGTERM reach the trap at once
  if [ "$HOLD" = 0 ]; then sim_log "holding until Ctrl-C"; while true; do sleep 3600 & wait $!; done
  else sim_log "holding ${HOLD}s"; sleep "$HOLD" & wait $!; fi
fi

if ! sim_cleanup; then rc=1; fi
echo "SWARM_RESULT n=$SWARM_N mode=$SWARM_MODE rc=$rc logs=$RUN_DIR" | tee -a "$RUN_DIR/summary.txt"
exit $rc
