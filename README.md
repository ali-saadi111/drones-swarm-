# swarmsim

A digital twin for testing autonomous quadcopter software before it flies: PX4 SITL (the same
firmware as the real drones) in Gazebo Harmonic, talking to your autonomy through ROS 2 Jazzy
over uXRCE-DDS, with a Next.js mission-control dashboard.

Scope: mapping, surveying and cooperative swarm flight.

**Status:** Phase 6 (full dashboard) done; Phase 7 (scenarios, metrics, batch runs) next. See `docs/STATE.md`.

## Setup
1. Windows side: `docs/SETUP_WINDOWS.md`
2. Inside WSL2 Ubuntu 24.04: `./setup/bootstrap.sh`, then `./setup/verify_setup.sh`
3. Build PX4 SITL and the ROS 2 workspace:
   `(cd external/PX4-Autopilot && make px4_sitl)` and `tools/build_ws.sh`

## Phase 6: full dashboard
- `tools/phase6_demo.sh`: six drones wait on the ground; open http://localhost:3000, press N, draw
  the survey area, *Assign and start*; pause / resume / abort there, Space pauses the simulation,
  S injects weather and failures, P is presenter mode. `DASH_RECORD=1` records a bag.
- `tools/replay.sh logs/swarm/<run>/bag`: the same dashboard on a recorded run, with a scrubber.
- http://localhost:3000/calibrate and `docs/PROJECTOR_CHECK.md` before a demo.
- What is on screen and every key: `docs/DASHBOARD.md`. Checks: `cd dashboard && npm run verify`.

## Phase 5: reference autonomy
- `tools/phase5_demo.sh`: six drones split the survey block, the map grows on the dashboard
  (http://localhost:3000), drone 3 loses a motor, drone 5 goes home on low battery, the others
  fly their lanes.
- `tools/phase5.sh base fail formation report`: the acceptance runs → `docs/phase5_results.md`.
- Your own autonomy: replace `autonomy/`; the topics it may use are in `docs/INTERFACE.md`.

## Phase 4: weather, failures, radio
- `tools/swarm.sh --env` adds the environment: `/swarm/inject` (one control point), the sensor
  weather/drop stage, the battery pack model and the drone-to-drone radio relay.
  `ros2 run swarmsim_env inject drone_3 gps_loss`, `inject world wind speed=8 turb=moderate`.
- `tools/swarm.sh --dashboard --scenario demo_wind_gps`: the Phase 4 demo (press S on the
  dashboard for the scenario panel).
- `tools/build_px4.sh`: applies the SITL-only patch in `patches/px4/` (DECISIONS D-029) and
  rebuilds PX4; without it GPS/baro/mag/IMU failure injection is acked but does nothing.
- What each failure does: `docs/FAILURES.md`. Checks: `tools/phase4_*.sh`.

## Phase 3: the world
- `worlds/langnau.yaml`: a 1.5 km square at the edge of Langnau im Emmental (CH): town blocks,
  farmland, forest, hills, power lines. A new world is a new YAML.
- `tools/fetch_world_data.py langnau`: downloads terrain, imagery, buildings (swisstopo) and
  roads / trees / power lines (OpenStreetMap) into `data/` (not in git).
- `tools/frame_world.py langnau [--write]`: picks the centre, launch site and survey points.
- `tools/build_world.py langnau`: builds `worlds/generated/langnau/{full,lite}/world.sdf`.
- `tools/phase3_survey.sh`: GPS vs Gazebo truth and terrain vs DEM at the survey points.
- Data: © swisstopo; © OpenStreetMap contributors (ODbL). See `docs/DECISIONS.md`.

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
