#!/usr/bin/env bash
# Unattended batch of scenario runs, headless, with a comparison report (Phase 7).
#   tools/batch.sh [--label NAME] [--seed S] [--no-report] ITEM...
#   ITEM = scenarios/NAME.yaml[:N]
#
# A scenario with a randomize: block runs indices 1..N (N = its runs:, or :N), each a different
# draw from the seed; one without runs index 0 N times (N = its repeat:, or :N): the same inputs
# again, which shows how far the outcome of identical inputs spreads. Each run is ./launch.sh
# (tools/launch.sh: generate, fly, record a bag, score). A run that fails does not stop the batch.
# Results: logs/batch/<label>/  batch.log, batch.jsonl (one metrics line per run), <scenario>_iXX_rY
# -> the run's log folder, inputs under the same name, report.md + report.json.
# Resumable: run it again with the same --label and the runs already in batch.jsonl (finished and
# scored) are skipped, so a batch cut off by a shutdown continues from its first unfinished run.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
LABEL=""; SEED=(); REPORT=1; ITEMS=()
while (($#)); do
  case "$1" in
    --label) LABEL="$2"; shift ;;
    --seed) SEED=(--seed "$2"); shift ;;
    --no-report) REPORT="" ;;
    -h|--help) sed -n 2,12p "$0"; exit 0 ;;
    *) ITEMS+=("$1") ;;
  esac
  shift
done
[ ${#ITEMS[@]} -gt 0 ] || { sed -n 2,12p "$0"; exit 2; }
LABEL="${LABEL:-batch_$(date +%Y%m%d-%H%M%S)}"
OUT="$REPO/logs/batch/$LABEL"; mkdir -p "$OUT"
log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*" | tee -a "$OUT/batch.log"; }
STOP=""
trap 'STOP=1; log "interrupted: finishing this run'"'"'s cleanup, then stopping"' INT TERM
# the plan: scenario index repetition
PLAN=()
for it in "${ITEMS[@]}"; do
  f="${it%%:*}"; n=""; [ "$it" != "$f" ] && n="${it##*:}"
  [ -f "$f" ] || f="scenarios/$f.yaml"
  read -r rnd runs rep < <(python3 -c "import yaml,sys;s=yaml.safe_load(open(sys.argv[1]));print(int('randomize' in s), s.get('runs',1), s.get('repeat',1))" "$f")
  if [ "$rnd" = 1 ]; then for i in $(seq 1 "${n:-$runs}"); do PLAN+=("$f $i 1"); done
  else for r in $(seq 1 "${n:-$rep}"); do PLAN+=("$f 0 $r"); done; fi
done
log "batch $LABEL: ${#PLAN[@]} runs (${ITEMS[*]}) ${SEED[*]} at $(git rev-parse --short HEAD)$(git diff --quiet || echo +dirty)"
for p in "${PLAN[@]}"; do
  [ -n "$STOP" ] && break
  read -r f i r <<<"$p"
  name="$(basename "$f" .yaml)_i$(printf %02d "$i")_r$r"
  IN="$OUT/$name.inputs"
  if [ -f "$OUT/batch.jsonl" ] && grep -q "\"name\": \"$name\"" "$OUT/batch.jsonl"; then
    log "$name: already done, skipped"; continue
  fi
  rm -rf "$IN"
  log "$name: start"
  # stdin from /dev/null, foreground: Ctrl-C reaches swarm.sh, which stops everything it started
  tools/launch.sh "$f" --index "$i" "${SEED[@]}" --inputs "$IN" >"$OUT/$name.out" 2>&1 < /dev/null
  rc=$?
  d=$(grep -o '^RUN_DIR=.*' "$OUT/$name.out" | tail -1 | cut -d= -f2)
  if [ -z "$d" ] || [ ! -f "$d/metrics.json" ]; then log "$name: no result (rc $rc), see $name.out"; continue; fi
  ln -sfn "$d" "$OUT/$name"
  python3 -c "import json,sys;m=json.load(open(sys.argv[1]));m.update(name=sys.argv[2],scenario=sys.argv[3],index=int(sys.argv[4]),repeat=int(sys.argv[5]),rc=int(sys.argv[6]));print(json.dumps(m,default=str))" \
    "$d/metrics.json" "$name" "$(basename "$f" .yaml)" "$i" "$r" "$rc" >>"$OUT/batch.jsonl"
  log "$name: $(grep '^METRICS' "$OUT/$name.out" | tail -1) ($(basename "$d"))"
done
[ -n "$REPORT" ] && PYTHONNOUSERSITE=1 python3 tools/batch_report.py "$OUT" | tail -1
exit 0
