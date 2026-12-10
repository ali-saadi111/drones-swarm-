#!/usr/bin/env bash
# Phase 1 GPU gate: x500 + 1280x720@30 Hz camera + 16-ch 3D GPU LiDAR @10 Hz, both bridged to
# ROS 2. Measures for --duration seconds: real-time factor, sensor rates (wall and sim time),
# GPU utilisation and VRAM (nvidia-smi), CPU %. Also records the GL renderer the Gazebo
# process actually got (from Ogre's log), not just what glxinfo says.
#
#   tools/phase1_gpu_gate.sh [--headless] [--duration 60]
#
# Prints a table and 'GPU_GATE {json}'; logs in logs/phase1_gpu/<timestamp>/.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DURATION=60
while (($#)); do
  case "$1" in
    --headless) export HEADLESS=1 ;;
    --duration) DURATION="$2"; shift ;;
    -h|--help) sed -n 2,9p "$0"; exit 0 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac
  shift
done

export SIM_MODEL=x500_sensors SIM_AUTOSTART=4001      # 4001 = PX4's gz_x500 airframe
RUN_DIR="$REPO/logs/phase1_gpu/$(date +%Y%m%d-%H%M%S)-$([ -n "${HEADLESS:-}" ] && echo headless || echo gui)"
mkdir -p "$RUN_DIR"
# shellcheck source=sim_common.sh
source "$REPO/tools/sim_common.sh"
trap 'sim_cleanup; exit 130' INT TERM
sim_log "=== GPU gate (headless=${HEADLESS:-0}, ${DURATION}s)"
sim_preclean
OGRE_LOG="$HOME/.gz/rendering/ogre2.log"
: > "$OGRE_LOG" 2>/dev/null || true

sim_start_agent
sim_start_px4
if ! sim_wait_px4_ready 120 || ! sim_px4_params; then sim_cleanup; exit 1; fi
sim_start_bridge bridges \
  "/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock" \
  "/swarmsim/camera/image@sensor_msgs/msg/Image[gz.msgs.Image" \
  "/swarmsim/lidar/points@sensor_msgs/msg/PointCloud2[gz.msgs.PointCloudPacked"
sleep 8   # let rendering sensors and the bridge settle

# GL renderer as seen by the gz process(es): Ogre's log + the process environment.
GZ_PID="$(pgrep -f "gz sim.*-s" | head -n1)"
GZ_GALLIUM="$(tr '\0' '\n' < "/proc/$GZ_PID/environ" 2>/dev/null | grep -m1 '^GALLIUM_DRIVER=' || echo 'GALLIUM_DRIVER=<unset>')"
GL_RENDERER="$(grep -m1 'GL_RENDERER' "$OGRE_LOG" 2>/dev/null | sed 's/.*GL_RENDERER = //')"
sim_log "gz server pid $GZ_PID: $GZ_GALLIUM; Ogre GL_RENDERER: ${GL_RENDERER:-<none>}"

# GPU sampler (1 Hz) and CPU counters, then the measurement window.
sim_start gpu_samples nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits -l 1
read -r _ u1 n1 s1 i1 w1 q1 sq1 st1 _ < /proc/stat
sim_log "measuring ${DURATION}s"
ros2 run swarmsim_bringup sensor_rates --ros-args -p duration_s:="$DURATION.0" -p warmup_s:=2.0 \
  -p image_topics:="['/swarmsim/camera/image']" -p cloud_topics:="['/swarmsim/lidar/points']" \
  >"$RUN_DIR/sensor_rates.log" 2>&1
read -r _ u2 n2 s2 i2 w2 q2 sq2 st2 _ < /proc/stat
RATES="$(grep -m1 '^SENSOR_RATES ' "$RUN_DIR/sensor_rates.log" | sed 's/^SENSOR_RATES //')"
sim_cleanup

python3 - "$RUN_DIR" "${HEADLESS:-0}" "$RATES" "$GL_RENDERER" "$GZ_GALLIUM" \
  "$u1 $n1 $s1 $i1 $w1 $q1 $sq1 $st1" "$u2 $n2 $s2 $i2 $w2 $q2 $sq2 $st2" <<'PY'
import json, sys, statistics as st
run_dir, headless, rates, gl, gallium, c1, c2 = sys.argv[1:8]
r = json.loads(rates) if rates else {'topics': {}, 'rtf': None}
a = list(map(int, c1.split())); b = list(map(int, c2.split()))
busy = sum(b[i] - a[i] for i in (0, 1, 2, 5, 6, 7)); idle = sum(b[i] - a[i] for i in (3, 4))
cpu = round(100.0 * busy / (busy + idle), 1) if busy + idle else None
util, mem, total = [], [], None
for line in open(f'{run_dir}/gpu_samples.log'):
    try:
        u, m, t = [float(x) for x in line.split(',')]
        util.append(u); mem.append(m); total = t
    except ValueError:
        pass
cam = r['topics'].get('/swarmsim/camera/image', {}); lid = r['topics'].get('/swarmsim/lidar/points', {})
out = {
  'mode': 'headless' if headless == '1' else 'gui', 'gl_renderer': gl or None, 'gz_env': gallium,
  'rtf': r.get('rtf'),
  'camera_wall_hz': cam.get('wall_hz'), 'camera_sim_hz': cam.get('sim_hz'),
  'lidar_wall_hz': lid.get('wall_hz'), 'lidar_sim_hz': lid.get('sim_hz'),
  'gpu_util_mean': round(st.mean(util), 1) if util else None,
  'gpu_util_max': max(util) if util else None,
  'vram_mb_max': max(mem) if mem else None, 'vram_mb_total': total,
  'cpu_pct_mean': cpu, 'cpu_threads': None,
}
import os; out['cpu_threads'] = os.cpu_count()
ok_rtf = out['rtf'] is not None and out['rtf'] >= 0.8
ok_cam = (out['camera_wall_hz'] or 0) >= 30 * 0.8
ok_lid = (out['lidar_wall_hz'] or 0) >= 10 * 0.8
ok_gpu = bool(gl) and 'llvmpipe' not in gl.lower()
out['pass'] = {'rtf': ok_rtf, 'camera': ok_cam, 'lidar': ok_lid, 'gpu_renderer': ok_gpu}
out['go'] = all(out['pass'].values())
print('GPU_GATE ' + json.dumps(out, sort_keys=True))
json.dump(out, open(f'{run_dir}/gpu_gate.json', 'w'), indent=1, sort_keys=True)
PY
