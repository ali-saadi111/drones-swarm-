#!/usr/bin/env bash
# One-command launch of a scenario file (Phase 7): resolve it, fly it, score it.
#   ./launch.sh scenarios/<name>.yaml [--seed S] [--index I] [--gazebo] [--dashboard]
#               [--no-record] [--inputs DIR] [--timeout S]
#
#   1. tools/scenario_gen.py turns the scenario + seed + index into the run's exact inputs
#      (mission, timed events, per-drone variation, simulator seeds) -> INPUTS
#   2. tools/swarm.sh starts the world, the drones (with the variation), the environment, the flight
#      log and a ROS 2 bag of everything but raw images/clouds (RUN_DIR/bag; --no-record: none),
#      then tools/phase5_mission.sh runs the autonomy and the scenario until every drone has landed
#      or failed (or the timeout)
#   3. tools/metrics.py scores the run -> RUN_DIR/metrics.json
#
#   --gazebo     open the Gazebo window (default headless)
#   --dashboard  also serve the dashboard on http://localhost:3000 (it records its own bag instead)
#   --inputs D   where to write the inputs (default: a new folder under logs/launch/)
# Prints RUN_DIR=<the run's log folder> and METRICS ok=... at the end. Ctrl-C stops everything.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
SCEN="${1:?usage: ./launch.sh scenarios/NAME.yaml [--seed S] [--index I] [--gazebo] [--dashboard] [--no-record]}"; shift
[ -f "$SCEN" ] || SCEN="scenarios/$SCEN.yaml"
SCEN="$(realpath "$SCEN")"
grep -q '^mission:' "$SCEN" || { echo "$SCEN has no mission: it is an event list for tools/swarm.sh --scenario"; exit 2; }
WAIT=""; SEED=(); INDEX=0; HEAD=(--headless); DASH=(); REC=(--record); IN=""; TO=""
while (($#)); do
  case "$1" in
    --seed) SEED=(--seed "$2"); shift ;;
    --index) INDEX="$2"; shift ;;
    --gazebo) HEAD=() ;;
    --dashboard) DASH=(--dashboard); REC=() ;;
    --no-record) REC=() ;;
    --inputs) IN="$2"; shift ;;
    --timeout) TO="$2"; shift ;;
    --wait-start) WAIT=1 ;;
    -h|--help) sed -n 2,19p "$0"; exit 0 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac
  shift
done
IN="${IN:-$REPO/logs/launch/$(basename "$SCEN" .yaml)_$(date +%Y%m%d-%H%M%S)/inputs}"
mkdir -p "$IN"; IN="$(realpath "$IN")"
# this run's own files (generate.log, swarm.out, run -> log folder): beside inputs/ in a launch
# folder, or <name>.inputs.launch/ when the caller chose the inputs folder (tools/batch.sh puts
# every run's inputs in one batch folder, which must not be shared)
if [ "$(basename "$IN")" = inputs ]; then META="$(dirname "$IN")"; else META="$IN.launch"; fi
mkdir -p "$META"
PYTHONNOUSERSITE=1 python3 tools/scenario_gen.py "$SCEN" "$IN" "${SEED[@]}" --index "$INDEX" >"$META/generate.log" 2>&1 \
  || { cat "$META/generate.log"; exit 1; }
L() { python3 -c "import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])" "$IN/launch.json" "$1"; }
TIMEOUT="${TO:-$(L timeout_s)}"
MISSION_FILE=mission.yaml
if [ -n "$WAIT" ]; then
  # same inputs; the drones wait on the ground with this mission loaded until a start command
  # ({"cmd": "start"} on /gcs/mission_cmd: the dashboard's demo checklist sends it)
  python3 -c "import yaml,sys;m=yaml.safe_load(open(sys.argv[1]));m['standby']=True;yaml.safe_dump(m,open(sys.argv[2],'w'),sort_keys=True,default_flow_style=None,width=120)" "$IN/mission.yaml" "$IN/mission_wait_start.yaml"
  MISSION_FILE=mission_wait_start.yaml
fi
echo "launch: $(L scenario) seed $(L seed) index $INDEX -> $IN"
PAD=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('pad_spacing_m',''))" "$IN/launch.json")
tools/swarm.sh --drones "$(L drones)" --world "$(L world)" --spawn "$(L spawn)" --mount "$(L mount)" ${PAD:+--pad-spacing "$PAD"} \
  --env --log --seed "$(L gazebo_seed)" --variation "$IN/variation.json" "${HEAD[@]}" "${DASH[@]}" "${REC[@]}" \
  --then "mkdir -p \"\$RUN_DIR/inputs\" && cp '$IN'/* \"\$RUN_DIR/inputs/\" && git -C '$REPO' rev-parse HEAD >\"\$RUN_DIR/inputs/git_rev\" && (git -C '$REPO' diff --quiet || echo dirty >>\"\$RUN_DIR/inputs/git_rev\") && tools/phase5_mission.sh \"\$RUN_DIR/inputs/$MISSION_FILE\" \"\$RUN_DIR/inputs/scenario.yaml\" $TIMEOUT" \
  2>&1 | tee "$META/swarm.out"
D=$(grep -o 'logs=[^ ]*' "$META/swarm.out" | tail -1 | cut -d= -f2)
[ -n "$D" ] && [ -d "$D" ] || { echo "no run folder; see $META/swarm.out"; exit 1; }
ln -sfn "$D" "$META/run"
echo "RUN_DIR=$D"
PYTHONNOUSERSITE=1 python3 tools/metrics.py "$D" >"$D/metrics.log" 2>&1
python3 -c "import json,sys;m=json.load(open(sys.argv[1]));print('METRICS ok=%s'%m['ok'], ' '.join(f'{k}={v}' for k,v in m['pass'].items()), '| coverage', m['coverage'], '| map quality', (m.get('map') or {}).get('quality'), '| closest', m['separation']['min_m'], 'm | time', m['mission_time_s'], 's')" "$D/metrics.json" 2>/dev/null \
  || { echo "metrics failed: $D/metrics.log"; exit 1; }
