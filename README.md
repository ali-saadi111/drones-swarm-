# swarmsim

A digital twin for testing autonomous quadcopter software before it flies: PX4 SITL (the same
firmware as the real drones) in Gazebo Harmonic, talking to your autonomy through ROS 2 Jazzy
over uXRCE-DDS, with a Next.js mission-control dashboard.

Scope: mapping, surveying and cooperative swarm flight.

**Status:** Phase 2 (multi-drone, sensors, thin dashboard) done. See `docs/STATE.md`.

## Setup
1. Windows side: `docs/SETUP_WINDOWS.md`
2. Inside WSL2 Ubuntu 24.04: `./setup/bootstrap.sh`, then `./setup/verify_setup.sh`
3. Build PX4 SITL and the ROS 2 workspace:
   `(cd external/PX4-Autopilot && make px4_sitl)` and `tools/build_ws.sh`

## Phase 2
- `tools/demo.sh`: the swarm from `config/swarm.yaml` + dashboard on http://localhost:3000; all
  drones take off, hover 60 s, land; Ctrl-C stops everything.
- `tools/swarm.sh --drones N --mode lite|full [--headless] [--test hover] [--dashboard]`
- `tools/bench.sh`, `tools/bridge_compare.sh`, `tools/measure.sh`: the Phase 2 measurements.
- Interfaces: `docs/INTERFACE.md`.

## Phase 1 checks
- `tools/phase1_hover.sh [--headless] [--runs N]`: arm, 5 m, hover 30 s, land, over ROS 2 only.
- `tools/phase1_gpu_gate.sh [--headless]`: camera + 3D LiDAR load, RTF and sensor rates.

Versions and why: `docs/VERSIONS.md`. Design choices: `docs/DECISIONS.md`.

## Running
Added as phases land (`./launch.sh scenarios/<name>.yaml`, `./demo.sh`, `./demo.sh --replay`).

## Extending
How to add worlds, scenarios and autonomy packages is documented as each part is built.
