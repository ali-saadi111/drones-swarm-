# Sourced by tools/swarm.sh --feed (needs sim_common.sh helpers and RUN_DIR).
# Starts the dashboard feed node (telemetry, camera thumbnails), the pause control and the WebSocket bridge
# chosen in DECISIONS D-006. DASH_RECORD=1 also records the dashboard topics to $RUN_DIR/bag (the
# replay input, D-036).
#   DASH_BRIDGE=foxglove (default) | rosbridge      DASH_PORT (default 8765 / 9090)
# Topics the dashboard may see (raw sensor topics never reach the socket):
DASH_TOPICS='^/swarm/.*|^/dash/.*|^/gcs/(map_preview|coverage|events)$|^/replay/.*|^/clock$'
feed_start() {
  local bridge="${DASH_BRIDGE:-foxglove}"
  sim_start dashboard_feed env SWARM_JSON="$RUN_DIR/swarm.json" \
    ros2 run swarmsim_bringup dashboard_feed --ros-args -p use_sim_time:=true ${DASH_FEED_ARGS:-}
  sim_start sim_control env SWARM_JSON="$RUN_DIR/swarm.json" ros2 run swarmsim_bringup sim_control
  case "$bridge" in
    foxglove)
      sim_start ws_bridge ros2 run foxglove_bridge foxglove_bridge --ros-args \
        -p port:="${DASH_PORT:-8765}" -p address:=0.0.0.0 -p use_sim_time:=true \
        -p "topic_whitelist:=['^/swarm/.*','^/dash/.*','^/gcs/map_preview$','^/gcs/coverage$','^/gcs/events$','^/replay/state$','^/clock$']" \
        -p "client_topic_whitelist:=['^/gcs/mission_cmd$','^/swarm/sim_control$','^/replay/control$']" \
        -p send_buffer_limit:=10000000 ;;
    rosbridge)
      sim_start ws_bridge ros2 launch rosbridge_server rosbridge_websocket_launch.xml \
        port:="${DASH_PORT:-9090}" address:=0.0.0.0 ;;
    *) sim_log "unknown DASH_BRIDGE=$bridge"; return 1 ;;
  esac
  if [ "${DASH_RECORD:-0}" = 1 ]; then
    sim_start bag_record ros2 bag record -o "$RUN_DIR/bag" -e "$DASH_TOPICS" --exclude-regex '^/swarm/sim_control$|^/dash/drone_[0-9]+/cloud$'
  fi
  sleep 3
  sim_log "dashboard feed + $bridge bridge up${DASH_RECORD:+ (recording)}"
}
