#!/usr/bin/env bash
# Measure a running swarm (called by tools/swarm.sh --then, which sets RUN_DIR and SWARM_N).
# Runs one sensor_check per drone in parallel (rates + noise), plus RTF from /clock, and samples
# total CPU (/proc/stat), RAM used (/proc/meminfo) and GPU util / VRAM (nvidia-smi) once a second.
# Writes $RUN_DIR/measure.json and prints 'MEASURE {json}'.
#   MEASURE_S (default 30)   EXTRA_CMD: optional command run alongside (e.g. a dashboard fps probe)
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
S="${MEASURE_S:-30}"
OUT="$RUN_DIR/measure"; mkdir -p "$OUT"
export PYTHONNOUSERSITE=1

( end=$((SECONDS + S + 5))
  while ((SECONDS < end)); do
    echo "$(date +%s.%N) $(head -1 /proc/stat) MEM $(awk '/MemTotal/{t=$2}/MemAvailable/{a=$2}END{print t-a}' /proc/meminfo) GPU $(nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' ')"
    sleep 1
  done ) > "$OUT/samples.txt" &
SP=$!
pids=()
# Gazebo's own IMU for drone 1 (before PX4), to compare with PX4's sensor_combined.
W=$(python3 -c "import json;print(json.load(open('$RUN_DIR/swarm.json'))['world'])")
G="/world/$W/model/drone_1/link/base_link/sensor/imu_sensor/imu"
ros2 run ros_gz_bridge parameter_bridge "$G@sensor_msgs/msg/Imu[gz.msgs.IMU" \
  --ros-args -r "$G:=/drone_1/gz/imu" -r __node:=imu_probe_bridge > "$OUT/imu_bridge.log" 2>&1 &
IMU_BRIDGE=$!
sleep 2
for k in $(seq 1 "$SWARM_N"); do
  DRONES=$k CHECK_S=$S MAX_FRAMES=40 SWARM_JSON="$RUN_DIR/swarm.json" \
    ros2 run swarmsim_bringup sensor_check > "$OUT/check_$k.log" 2>&1 &
  pids+=($!)
done
ros2 run swarmsim_bringup sensor_rates --ros-args -p duration_s:="$S".0 -p use_sim_time:=false \
  > "$OUT/rtf.log" 2>&1 &
pids+=($!)
[ -n "${EXTRA_CMD:-}" ] && { bash -c "$EXTRA_CMD" > "$OUT/extra.log" 2>&1 & pids+=($!); }
for p in "${pids[@]}"; do wait "$p"; done
kill "$SP" "$IMU_BRIDGE" 2>/dev/null; wait "$SP" "$IMU_BRIDGE" 2>/dev/null

python3 - "$OUT" "$SWARM_N" <<'EOF'
import json, sys, glob, re
out, n = sys.argv[1], int(sys.argv[2])
res = {'drones': {}}
for k in range(1, n + 1):
    line = [l for l in open(f'{out}/check_{k}.log') if l.startswith('SENSOR_CHECK ')]
    if line:
        res['drones'].update(json.loads(line[0][13:])['drones'])
    else:
        res['drones'][f'drone_{k}'] = {'error': 'no SENSOR_CHECK line'}
rtf = [l for l in open(f'{out}/rtf.log') if l.startswith('SENSOR_RATES ')]
res['rtf'] = json.loads(rtf[0][13:])['rtf'] if rtf else None
rows = []
for l in open(f'{out}/samples.txt'):
    p = l.split()
    try:
        cpu = list(map(int, p[2:12])); mem = int(p[p.index('MEM') + 1])
        g = p[p.index('GPU') + 1].split(',') if 'GPU' in p and p.index('GPU') + 1 < len(p) else ['nan', 'nan']
        rows.append((cpu, mem, float(g[0]), float(g[1])))
    except Exception:
        pass
rows = rows[3:-2] if len(rows) > 8 else rows      # drop start-up and tail
if len(rows) >= 2:
    a, b = rows[0][0], rows[-1][0]
    idle = (b[3] + b[4]) - (a[3] + a[4]); tot = sum(b) - sum(a)
    res['cpu_pct'] = round(100 * (1 - idle / tot), 1)        # of all WSL processors
    res['ram_used_gb'] = round(max(r[1] for r in rows) / 1048576, 2)
    res['gpu_pct_mean'] = round(sum(r[2] for r in rows) / len(rows), 1)
    res['gpu_pct_max'] = max(r[2] for r in rows)
    res['vram_gb_max'] = round(max(r[3] for r in rows) / 1024, 2)
json.dump(res, open(f'{out}/../measure.json', 'w'), indent=1, sort_keys=True)
print('MEASURE ' + json.dumps(res, sort_keys=True))
EOF
