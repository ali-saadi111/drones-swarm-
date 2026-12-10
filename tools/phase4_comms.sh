#!/usr/bin/env bash
# Phase 4 comms check: the radio relay must deliver what it was configured to (loss, latency,
# jitter within 10 %), cut a link that is down, and cap bandwidth. Drones hover so the range model
# uses real distances. Results: logs/phase4/comms_<ts>/probe_*.json
#   N=4 tools/phase4_comms.sh   (N drones, default 4)
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$REPO/logs/phase4/comms_$(date +%Y%m%d_%H%M%S)"; mkdir -p "$OUT"
cat > "$OUT/run.sh" <<EOS
set -u
inj() { ros2 run swarmsim_env inject "\$@" --ros-args -p use_sim_time:=true; }
probe() { ros2 run swarmsim_env comms_probe --ros-args -p use_sim_time:=true -p duration_s:=\$1.0 -p rate_hz:=\$2.0 -p payload_bytes:=\$3 \
  | grep '^COMMS_PROBE' | sed 's/^COMMS_PROBE //' > "$OUT/probe_\$4.json"; }
sleep 15
inj world comms range_m=5000 max_range_m=10000 loss=0.10 latency_ms=80 jitter_ms=15 bw_kbps=250 seed=1
probe 60 20 200 base
inj world comms range_m=6 max_range_m=40 loss=0.0 latency_ms=20 jitter_ms=5 bw_kbps=250 seed=2
probe 60 20 200 range
inj world comms range_m=5000 max_range_m=10000 loss=0.0 latency_ms=20 jitter_ms=5 bw_kbps=64 seed=3
probe 30 40 400 bandwidth
inj world comms range_m=5000 max_range_m=10000 loss=0.0 latency_ms=20 jitter_ms=5 bw_kbps=250 seed=4
inj drone_2 comms_down
sleep 3   # let the 64 kbps backlog from the bandwidth test drain before measuring
probe 30 20 200 link_down
inj drone_2 comms_up
EOS
"$REPO/tools/swarm.sh" --drones "${N:-4}" --headless --env --test hover --hover-s 260 --with "bash '$OUT/run.sh'" 2>&1 | tee "$OUT/swarm.out"
PYTHONNOUSERSITE=1 python3 "$REPO/tools/phase4_comms_report.py" "$OUT"
