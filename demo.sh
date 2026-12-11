#!/usr/bin/env bash
# The signature demo (brief section 11): scenarios/signature.yaml with its fixed seed, Gazebo
# headless, the production dashboard opening in presenter mode on Windows.
#   ./demo.sh               the scripted showcase: checklist, take-off, survey, wind, drone 3's
#                           critical battery (sim 104 s, ~75 s after take-off), re-allocation, debrief;
#                           ~40 s to take-off (the checklist must pass first), ~6.5 min more to the debrief
#   ./demo.sh --gazebo      also the Gazebo window, set up for a projector (config/gz_gui_demo.config)
#   ./demo.sh --draw        the swarm waits on the ground; draw the survey area in the dashboard (N),
#                           Assign and start; the same wind and battery events follow (not repeatable)
#   ./demo.sh --replay      no simulator: the recorded signature run (bags/demo/signature, Git LFS)
#   --no-browser            print the address instead of opening it (http://localhost:3000)
# Stops by itself after the mission (all drones landed or failed) or with Ctrl-C; every process
# it started is stopped. Logs: logs/swarm/<time>/ (a dashboard bag in bag/, the metrics, the map).
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO"
MODE=run; GZ=(); BROWSER=1
while (($#)); do
  case "$1" in
    --gazebo) GZ=(--gazebo); export GZ_GUI_CONFIG="$REPO/config/gz_gui_demo.config" ;;
    --draw) MODE=draw ;;
    --replay) MODE=replay ;;
    --no-browser) BROWSER="" ;;
    -h|--help) sed -n 2,14p "$0"; exit 0 ;;
    *) echo "unknown option $1 (see ./demo.sh --help)"; exit 2 ;;
  esac
  shift
done

# open the dashboard in the Windows browser once it answers (gives up after 3 minutes)
open_dashboard() {
  local url="$1"
  (
    for _ in $(seq 180); do curl -sf -o /dev/null http://localhost:3000 && break; sleep 1; done
    if [ -n "$BROWSER" ] && command -v cmd.exe >/dev/null 2>&1; then
      cd /mnt/c 2>/dev/null; cmd.exe /c start "" "$url" >/dev/null 2>&1 \
        && echo "demo: opened $url (press P or F11 for full screen)" || echo "demo: open $url"
    else
      echo "demo: open $url"
    fi
  ) &
}

case "$MODE" in
  run)
    open_dashboard "http://localhost:3000/?demo=1"
    # the drones wait on the ground with the mission loaded; the dashboard starts it once the
    # pre-flight checklist passed (?demo=1): with --no-browser, open that address to start it.
    DASH_RECORD=1 exec tools/launch.sh scenarios/signature.yaml --dashboard --wait-start "${GZ[@]}" ;;
  draw)
    # the signature's timed events, but they start only once every drone is airborne
    IN="$REPO/logs/launch/draw_$(date +%Y%m%d-%H%M%S)"
    python3 tools/scenario_gen.py scenarios/signature.yaml "$IN" >/dev/null || exit 1
    open_dashboard "http://localhost:3000/?presenter=1"
    exec tools/swarm.sh --drones 6 $([ ${#GZ[@]} -eq 0 ] && echo --headless) --env --log --dashboard --mount survey \
      --seed "$(python3 -c "import json;print(json.load(open('$IN/launch.json'))['gazebo_seed'])")" \
      --variation "$IN/variation.json" \
      --pad-spacing "$(python3 -c "import json;print(json.load(open('$IN/launch.json'))['pad_spacing_m'])")" \
      --then "tools/phase5_mission.sh autonomy/missions/standby_langnau.yaml '$IN/scenario.yaml' 3600" ;;
  replay)
    BAG="$REPO/bags/demo/signature"
    [ -f "$BAG/metadata.yaml" ] || { echo "demo: $BAG missing (git lfs pull)"; exit 1; }
    if head -c 100 "$BAG"/*.mcap | grep -q "git-lfs"; then echo "demo: the bag is an LFS pointer: run git lfs pull"; exit 1; fi
    open_dashboard "http://localhost:3000/?presenter=1"
    exec tools/replay.sh "$BAG" ;;
esac
