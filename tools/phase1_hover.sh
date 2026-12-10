#!/usr/bin/env bash
# Phase 1 acceptance flight: PX4 SITL x500 in Gazebo, uXRCE-DDS agent, /clock bridge, and the
# hover_test node (arm, 5 m, hover 30 s, land, disarm). Every run starts and stops everything.
#
#   tools/phase1_hover.sh [--headless] [--runs N]
#
# Logs: logs/phase1/<timestamp>/run<k>/ ; summary in logs/phase1/<timestamp>/summary.txt
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNS=1
while (($#)); do
  case "$1" in
    --headless) export HEADLESS=1 ;;
    --runs) RUNS="$2"; shift ;;
    -h|--help) sed -n 2,7p "$0"; exit 0 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac
  shift
done

TOP="$REPO/logs/phase1/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$TOP"
ln -sfn "$TOP" "$REPO/logs/phase1/latest"
SUMMARY="$TOP/summary.txt"
PASSES=0

for k in $(seq 1 "$RUNS"); do
  RUN_DIR="$TOP/run$k"; mkdir -p "$RUN_DIR"
  # shellcheck source=sim_common.sh
  source "$REPO/tools/sim_common.sh"
  trap 'sim_cleanup; exit 130' INT TERM
  sim_log "=== run $k/$RUNS (headless=${HEADLESS:-0})"
  sim_preclean

  ok=0
  sim_start_agent
  sim_start_px4
  if sim_wait_px4_ready 120 && sim_px4_params; then
    sim_start_bridge clock_bridge "/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock"
    sim_log "running hover_test"
    ros2 run swarmsim_bringup hover_test --ros-args -p use_sim_time:=true \
      >"$RUN_DIR/hover_test.log" 2>&1
    rc=$?
    result="$(grep -m1 '^HOVER_RESULT ' "$RUN_DIR/hover_test.log" | sed 's/^HOVER_RESULT //')"
    sim_log "hover_test exit $rc"
    [ "$rc" -eq 0 ] && ok=1
  else
    result='{"pass": false, "reason": "px4 did not become ready"}'
  fi

  if sim_cleanup; then clean=yes; else clean=NO; fi
  [ "$ok" = 1 ] && [ "$clean" = yes ] && PASSES=$((PASSES+1))
  echo "run$k ok=$ok clean=$clean $result" | tee -a "$SUMMARY"
  trap - INT TERM
done

echo "PHASE1_HOVER passes=$PASSES/$RUNS logs=$TOP" | tee -a "$SUMMARY"
if [ "$PASSES" -eq "$RUNS" ]; then exit 0; else exit 1; fi
