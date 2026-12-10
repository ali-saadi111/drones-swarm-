# Sourced by tools/swarm.sh --feed (needs sim_common.sh helpers and RUN_DIR).
# Starts the dashboard feed node and the WebSocket bridge chosen in DECISIONS D-006.
#   DASH_BRIDGE=foxglove (default) | rosbridge      DASH_PORT (default 8765 / 9090)
feed_start() {
  local bridge="${DASH_BRIDGE:-foxglove}"
  sim_start dashboard_feed env SWARM_JSON="$RUN_DIR/swarm.json" \
    ros2 run swarmsim_bringup dashboard_feed --ros-args -p use_sim_time:=true ${DASH_FEED_ARGS:-}
  case "$bridge" in
    foxglove)
      # Only the dashboard topics are offered; heavy raw sensor topics never reach the socket.
      sim_start ws_bridge ros2 run foxglove_bridge foxglove_bridge --ros-args \
        -p port:="${DASH_PORT:-8765}" -p address:=0.0.0.0 -p use_sim_time:=true \
        -p "topic_whitelist:=['^/swarm/.*','^/dash/.*','^/gcs/map_preview$','^/gcs/coverage$','^/clock$']" \
        -p send_buffer_limit:=10000000 ;;
    rosbridge)
      sim_start ws_bridge ros2 launch rosbridge_server rosbridge_websocket_launch.xml \
        port:="${DASH_PORT:-9090}" address:=0.0.0.0 ;;
    *) sim_log "unknown DASH_BRIDGE=$bridge"; return 1 ;;
  esac
  sleep 3
  sim_log "dashboard feed + $bridge bridge up"
}
