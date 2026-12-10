#!/usr/bin/env bash
# Benchmark grid: drones (1/4/6) x sensor mode (lite/full), headless, drones idle on the ground with
# every sensor bridged to ROS 2 and read by tools/measure.sh. One fresh sim per cell.
#   tools/bench.sh [--drones "1 4 6"] [--modes "lite full"] [--seconds 30]
# Writes logs/bench/<ts>/bench.json and bench.md (table), prints the table.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NS="1 4 6"; MODES="lite full"; SECS=30
while (($#)); do
  case "$1" in --drones) NS="$2"; shift ;; --modes) MODES="$2"; shift ;; --seconds) SECS="$2"; shift ;;
    *) echo "unknown option $1"; exit 2 ;; esac; shift
done
OUT="$REPO/logs/bench/$(date +%Y%m%d-%H%M%S)"; mkdir -p "$OUT"; ln -sfn "$OUT" "$REPO/logs/bench/latest"
for mode in $MODES; do
  for n in $NS; do
    echo "== $n drones, $mode"
    MEASURE_S=$SECS bash "$REPO/tools/swarm.sh" --drones "$n" --mode "$mode" --headless \
      --then "bash $REPO/tools/measure.sh" > "$OUT/run_${n}_${mode}.log" 2>&1
    d=$(readlink -f "$REPO/logs/swarm/latest")
    cp "$d/measure.json" "$OUT/measure_${n}_${mode}.json" 2>/dev/null || echo "   no measure.json ($d)"
  done
done
python3 - "$OUT" "$REPO/config/sensors.yaml" <<'EOF'
import json, sys, glob, os, re, yaml
out = sys.argv[1]
modes = yaml.safe_load(open(sys.argv[2]))['modes']
rows = []
for f in sorted(glob.glob(f'{out}/measure_*.json')):
    n, mode = re.match(r'.*measure_(\d+)_(\w+)\.json', f).groups()
    m = json.load(open(f)); n = int(n)
    cam = [d['camera'] for d in m['drones'].values() if 'camera' in d]
    lid = [d['lidar'] for d in m['drones'].values() if 'lidar' in d]
    c, l = modes[mode]['camera']['rate_hz'], modes[mode]['lidar']['rate_hz']
    worst = lambda xs, key, tgt: round(min(x[key] for x in xs) / tgt, 2) if xs else None
    rows.append(dict(n=n, mode=mode, rtf=m.get('rtf'), cpu=m.get('cpu_pct'), ram=m.get('ram_used_gb'),
                     gpu=m.get('gpu_pct_mean'), vram=m.get('vram_gb_max'),
                     cam_wall=worst(cam, 'wall_hz', c), cam_sim=worst(cam, 'sim_hz', c),
                     lid_wall=worst(lid, 'wall_hz', l), lid_sim=worst(lid, 'sim_hz', l)))
rows.sort(key=lambda r: (r['mode'], r['n']))
json.dump(rows, open(f'{out}/bench.json', 'w'), indent=1)
hdr = '| Drones | Mode | RTF | CPU % | RAM GB | GPU % | VRAM GB | Cam wall/sim | LiDAR wall/sim |'
lines = [hdr, '|---|---|---|---|---|---|---|---|---|']
for r in rows:
    lines.append(f"| {r['n']} | {r['mode']} | {r['rtf']} | {r['cpu']} | {r['ram']} | {r['gpu']} | {r['vram']} "
                 f"| {r['cam_wall']} / {r['cam_sim']} | {r['lid_wall']} / {r['lid_sim']} |")
lines.append('')
lines.append('Cam / LiDAR: slowest drone\'s rate as a fraction of configured (wall clock / sim time).')
lines.append('CPU % is of all 22 WSL processors; GPU % is the mean of 1 s nvidia-smi samples.')
open(f'{out}/bench.md', 'w').write('\n'.join(lines) + '\n')
print('\n'.join(lines))
EOF
