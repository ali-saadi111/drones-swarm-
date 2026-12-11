#!/usr/bin/env bash
# End-to-end check of the signature demo: runs ./demo.sh (no browser on Windows), watches it in a
# headless browser exactly as the audience would see it (dashboard/scripts/demo_check.mjs: a
# screenshot and the time of each of the seven beats), then checks the same beats in the logs.
#   tools/demo_check.sh [N]     N runs one after another (default 1) -> logs/demo_check/<time>_runK/
# Prints DEMO_RUN {json} per run. Headless Chromium draws on the CPU here, next to the simulator.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
N="${1:-1}"
for k in $(seq 1 "$N"); do
  OUT="$REPO/logs/demo_check/$(date +%Y%m%d-%H%M%S)_run$k"; mkdir -p "$OUT"
  ./demo.sh --no-browser >"$OUT/demo.out" 2>&1 < /dev/null &
  DEMO=$!
  # stopped early (Ctrl-C / kill): stop the demo too (demo.sh execs launch.sh, which runs swarm.sh)
  WATCH=""
  trap 'kill -TERM $WATCH 2>/dev/null; pkill -TERM -P "$DEMO" 2>/dev/null; kill -TERM "$DEMO" 2>/dev/null; wait; exit 130' INT TERM
  # the watcher in the background + wait, so a stop reaches the trap at once
  (cd dashboard && source ~/.nvm/nvm.sh >/dev/null && exec node scripts/demo_check.mjs "$OUT" 1200 >"$OUT/browser.out" 2>&1) &
  WATCH=$!
  wait "$WATCH"
  wait "$DEMO"
  D=$(grep -o '^RUN_DIR=.*' "$OUT/demo.out" | tail -1 | cut -d= -f2)
  PYTHONNOUSERSITE=1 python3 - "$OUT" "$D" <<'PY'
import json, os, sys
out, d = sys.argv[1], sys.argv[2]
b = json.load(open(os.path.join(out, 'beats.json'))) if os.path.exists(os.path.join(out, 'beats.json')) else {'beats': {}}
m = json.load(open(os.path.join(d, 'metrics.json'))) if d and os.path.exists(os.path.join(d, 'metrics.json')) else {}
ag = {}
for k in range(1, 7):
    p = os.path.join(d, f'agent_{k}.log')
    ag[k] = [json.loads(l[6:]) for l in open(p, errors='ignore') if l.startswith('AGENT {')] if os.path.exists(p) else []
ev = [x for e in ag.values() for x in e]
scen = [json.loads(l) for l in open(os.path.join(d, 'scenario_events.jsonl'))] if d and os.path.exists(os.path.join(d, 'scenario_events.jsonl')) else []
climb = sorted(x['t'] for x in ev if x['ev'].endswith('-> climb'))
bat = next((x for x in scen if x.get('target') == 'drone_3' and x.get('action') == 'battery'), None)
# the banner must come while PX4 is landing drone 3, not after: within 10 s of the injection
b6 = b['beats'].get('6', {})
banner_delay = round(b6['sim_t'] - bat['t_abs'], 1) if b6.get('sim_t') is not None and bat and bat.get('t_abs') is not None else None
if banner_delay is None and b6.get('sim_t') is not None:
    react = next((x['t'] for x in ag.get(3, []) if x['ev'].startswith('state survey -> rtl') or x['ev'].endswith('-> failed')), None)
    banner_delay = round(b6['sim_t'] - react, 1) if react is not None else None
wind = [x for x in scen if x.get('action') == 'wind']
d3 = [x['ev'] + (f" ({x['why']})" if x.get('why') else '') for x in ag.get(3, []) if x['ev'].startswith('state ')]
logs = {
    '1 checklist (agents armed after it)': bool(b['beats'].get('1')) and bool(climb) and (b['beats']['1'].get('sim_t') or 0) <= climb[0] + 5,
    '2 six drones climb within 20 s': len(climb) == 6 and climb[-1] - climb[0] <= 20,
    '3 area from the scenario file': bool(m.get('mission', {}).get('area') == [200, 210]),
    '4 lanes split (plan) and map grows': any(x['ev'] == 'plan' for x in ev) and (m.get('voxels') or 0) > 0,
    '5 wind 1.5 -> 6 m/s injected': len(wind) == 2 and wind[1].get('ok'),
    '6 drone 3 battery, PX4 landed it, lane re-allocated': bool(bat and bat.get('ok')) and any('failed' in s or 'landing' in s for s in d3)
        and any(x['ev'] == 'drone lost: lanes re-allocated' and x.get('lost') == 3 for x in ev)
        and banner_delay is not None and banner_delay <= 10,
    '7 mission over (all landed or failed)': bool(m.get('pass', {}).get('finished')),
}
res = {'out': out, 'run_dir': d, 'screen_beats': {k: v.get('wall_s') for k, v in b['beats'].items()},
       'screen_all_7': len(b['beats']) == 7, 'logs': logs, 'logs_all_7': all(logs.values()),
       'take_off_to_debrief_s': (b['beats'].get('7', {}).get('wall_s') or 0) - (b['beats'].get('2', {}).get('wall_s') or 0) if b['beats'].get('7') else None,
       'drone_3_states': d3, 'banner_delay_s': banner_delay, 'max_tilt_deg': b.get('max_tilt_deg'), 'page_errors': len(b.get('page_errors', [])),
       'metrics_ok': m.get('ok'), 'coverage': m.get('coverage')}
json.dump(res, open(os.path.join(out, 'result.json'), 'w'), indent=1)
print('DEMO_RUN ' + json.dumps(res))
PY
done
