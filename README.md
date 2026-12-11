# swarmsim

A digital twin for testing autonomous quadcopter software before it flies: PX4 SITL (the same
firmware as the real drones) in Gazebo Harmonic over a geo-referenced Swiss town, talking to your
autonomy through ROS 2 Jazzy over uXRCE-DDS, with a Next.js mission-control dashboard. Scope:
mapping, surveying and cooperative swarm flight.

**Status:** all phases (1–8) and the signature demo are built; what works, what was measured and
what is still unverified is in `docs/STATE.md`.

## Setup (once)
1. Windows side: `docs/SETUP_WINDOWS.md` (WSL2, GPU driver, port forwarding).
2. Inside WSL2 Ubuntu 24.04: `./setup/bootstrap.sh`, then `./setup/verify_setup.sh`.
3. Build PX4 SITL (with the SITL-only patch, D-029) and the ROS 2 workspace:
   `tools/build_px4.sh` and `tools/build_ws.sh`.
4. The world: `tools/fetch_world_data.py langnau && tools/build_world.py langnau` (data from
   swisstopo and OpenStreetMap; not in git).
5. The dashboard: `cd dashboard && npm ci --legacy-peer-deps && npm run build`. Optional Mapbox
   map: put `NEXT_PUBLIC_MAPBOX_TOKEN` in `dashboard/.env.local` (never commit it); without a
   token the dashboard uses its own labelled fallback map.
6. Demo bag for `./demo.sh --replay`: `git lfs pull`.

Open dashboards from Windows at http://localhost:3000.

## Running

| Command | What it does |
|---|---|
| `./demo.sh` | the signature demo: the dashboard opens in presenter mode and runs the checklist; once it passes the six take off (~40 s), survey, wind, drone 3's critical battery, re-allocation, debrief (~6.5 min more); Gazebo headless. With `--no-browser`, open the printed address to start it |
| `./demo.sh --gazebo` | the same with the Gazebo window set up for a projector |
| `./demo.sh --draw` | the swarm waits; draw the survey area in the dashboard (N) and start it |
| `./demo.sh --replay` | the recorded signature run, no simulator (`bags/demo/signature`, Git LFS) |
| `./launch.sh scenarios/<name>.yaml` | any scenario file, headless, recorded and scored (`--gazebo`, `--dashboard`, `--seed`, `--index`) |
| `tools/batch.sh scenarios/a.yaml scenarios/b.yaml:3 …` | unattended batch with a comparison report (`logs/batch/<label>/report.md`) |
| `tools/phase7.sh` | the Phase 7 acceptance: same-seed check, 10 randomized runs + 3 showcases × 3, `docs/phase7_batch.md` |
| `tools/demo_check.sh 3` | runs `./demo.sh` three times and checks each beat on screen and in the logs |
| `tools/replay.sh logs/swarm/<run>/bag` | any dashboard recording in the dashboard, with a scrubber |
| `tools/swarm.sh --help` | the launcher everything above uses (drones, sensor mode, world, environment, logs, bag) |

Every run writes `logs/swarm/<time>/`: one log per process, a flight log per drone (PX4 state +
Gazebo truth), the agents' events, the map (`map.bt`), the photos, a ROS 2 bag and
`metrics.json` (`tools/metrics.py`: completion, coverage, map quality, flight time, energy,
separation and near-misses, time to recover from each failure). Ctrl-C stops every process a
script started.

## Extending

- **A new world.** Copy `worlds/langnau.yaml`, set the anchor (lat/lon), size, data sources
  and launch site; `tools/fetch_world_data.py <name>`, `tools/frame_world.py <name> --write`,
  `tools/build_world.py <name>`. Use it with `world: <name>` in a scenario file (or
  `tools/swarm.sh --world <name>`). Coordinates: `docs/INTERFACE.md` → Frames.
- **A new scenario.** A YAML in `scenarios/` (format, every key and the failure kinds:
  `scenarios/README.md`); `./launch.sh scenarios/<name>.yaml`. Add `randomize:` ranges for
  domain randomization and `repeat:` / `runs:` for batches.
- **A new mission.** `autonomy/missions/*.yaml` (survey area, height, speed, separation,
  battery threshold); a scenario file points at it and may override keys.
- **Your own autonomy.** Replace or add packages next to `autonomy/swarmsim_autonomy`. A drone's
  software may use only its own namespace (`/drone_k/fmu/...`, its sensors, `radio/tx` and
  `radio/rx`); the rules and every topic are in `docs/INTERFACE.md` ("Swapping in your own
  autonomy"), and every run's isolation check enforces them. Start it from
  `tools/phase5_mission.sh` (the script `./launch.sh` runs once the sim is up).
- **More drones / other sensors.** `config/swarm.yaml` (1–10 drones, lite/full sensors,
  mappers vs scouts) and `config/sensors.yaml` (cameras, LiDAR, mounts, noise).
- **A new failure or weather effect.** `ros2_ws/src/swarmsim_env` (`env_manager` is the one
  control point, `/swarm/inject`); document it in `docs/FAILURES.md`.

## Documents

| | |
|---|---|
| `docs/STATE.md` | what works, what was measured (every phase's acceptance table), what is unverified |
| `docs/INTERFACE.md` | every topic, frame and rule between the sim, PX4, the autonomy and the dashboard |
| `docs/DECISIONS.md` | design choices and why (D-001 …) |
| `docs/VERSIONS.md` | pinned versions and why |
| `docs/SIM_VS_REALITY.md` | every approximation the simulator makes |
| `docs/SIM_TO_REAL.md` | moving the autonomy onto real PX4 quadcopters, safely, in stages |
| `docs/PROJECTOR_CHECK.md` | five-minute check before showing the demo on a projector |
| `docs/DASHBOARD.md` | what is on the dashboard and every key |
| `docs/FAILURES.md` | what each injected failure does |
| `docs/phase5_results.md`, `docs/phase7_batch.md` | measured results of the autonomy and the batch |
| `docs/BRIEF_REMAINING.md` | the brief for Phases 7–8, the demo and the deliverables |

Data: terrain, imagery and buildings © swisstopo; roads, trees and power lines © OpenStreetMap
contributors (ODbL).

## Earlier phase tools
- Phase 6: `tools/phase6_demo.sh` (standby swarm, plan the mission in the dashboard),
  http://localhost:3000/calibrate, `cd dashboard && npm run verify` (layout / contrast checks).
- Phase 5: `tools/phase5_demo.sh`, `tools/phase5.sh base fail formation report`.
- Phase 4: `tools/swarm.sh --env`, `ros2 run swarmsim_env inject drone_3 gps_loss`,
  `tools/swarm.sh --dashboard --scenario demo_wind_gps`, `tools/phase4_*.sh`.
- Phase 3: `tools/phase3_survey.sh` (GPS and terrain against truth at survey points).
- Phase 2: `tools/hover_demo.sh` (take off, hover, land), `tools/bench.sh`, `tools/measure.sh`.
- Phase 1: `tools/phase1_hover.sh`, `tools/phase1_gpu_gate.sh`.
