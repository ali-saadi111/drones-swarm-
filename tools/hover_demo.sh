#!/usr/bin/env bash
# Phase 2 demo: the swarm from config/swarm.yaml in Gazebo, the dashboard on
# http://localhost:3000 (open it in a browser on Windows), all drones take off together,
# hover 60 s, land; then everything stays up until Ctrl-C (which stops all of it).
#   tools/hover_demo.sh [--drones N] [--mode lite|full] [--headless]
exec "$(dirname "${BASH_SOURCE[0]}")/swarm.sh" --dashboard --test hover --hover-s 60 --hold 0 "$@"
