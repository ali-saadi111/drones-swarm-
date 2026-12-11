#!/usr/bin/env bash
# Does pausing Gazebo (as a dashboard "Space = pause" would) trip PX4 failsafes or break lockstep?
# 2 drones hover 60 s at 5 m; 25 s into the hover Gazebo is paused for 20 s (wall), then resumed.
# Judged from PX4's own log + the flight CSVs: failsafe flags, nav_state, hover error, sim clock.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
W="$(python3 -c "import yaml;print(yaml.safe_load(open('config/swarm.yaml'))['swarm'].get('world','langnau'))" 2>/dev/null || echo langnau)"
WITH="sleep 25; echo PAUSE \$(date +%s.%N); gz service -s /world/$W/control --reqtype gz.msgs.WorldControl --reptype gz.msgs.Boolean --timeout 3000 --req 'pause: true'; sleep 20; echo RESUME \$(date +%s.%N); gz service -s /world/$W/control --reqtype gz.msgs.WorldControl --reptype gz.msgs.Boolean --timeout 3000 --req 'pause: false'"
tools/swarm.sh --drones 2 --headless --log --test hover --hover-s 60 --with "$WITH"
