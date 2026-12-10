#!/usr/bin/env bash
# Run the remaining Phase 4 checks one after the other (each stops everything it started).
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
for step in "$@"; do
  echo "=== $(date +%T) $step"
  case "$step" in
    safe) tools/phase4_failures.sh patched safe ;;
    baro_mag) tools/phase4_failures.sh patched baro_mag ;;
    wind) tools/phase4_wind.sh ;;
    comms) N=4 tools/phase4_comms.sh ;;
    isolation) tools/phase4_isolation.sh ;;
    demo) tools/swarm.sh --headless --drones 6 --feed --scenario demo_wind_gps ;;
  esac
  rc=$?
  echo "=== $(date +%T) $step exit $rc"
done
