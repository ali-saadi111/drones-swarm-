<div align="center">

# swarmsim

**A digital twin for drone swarms. Six PX4 quadcopters survey a real Swiss town on their own,
while a mission-control dashboard shows every step.**

PX4 SITL v1.18 · ROS 2 Jazzy · Gazebo Harmonic · uXRCE-DDS · Next.js 16 · three.js

![swarmsim: six drones survey Langnau, the ground station shows the live map, telemetry and events](docs/media/hero.webp)

[Demo video (MP4)](docs/media/swarmsim-demo.mp4) · [What was measured](#results) ·
[Quick start](#quick-start) · [Architecture](#architecture) · [Limitations](#honest-limitations)

</div>

---

swarmsim tests autonomous quadcopter software before anything flies. Every drone runs **the same
PX4 flight firmware as a real one** (software-in-the-loop) inside **Gazebo Harmonic**, over a
1.5 km × 1.5 km geo-referenced model of Langnau im Emmental, Switzerland, built from swisstopo
terrain, aerial imagery and 3D buildings plus OpenStreetMap roads, forests and power lines. The
swarm's autonomy talks to PX4 only through **ROS 2 Jazzy over uXRCE-DDS**, exactly as it would on a
companion computer. The drones share a radio that loses and delays packets, and they split a survey
area into lanes, build a shared 3D map and keep their distance. When one of them fails, the others
take over its lanes. Wind, gusts, GNSS noise, sensor faults, motor loss and battery sag can be
injected at any moment. A **Next.js ground station** shows all of it live, or replays a recorded
run with a scrubbable timeline.

## Highlights

- **Real flight code.** PX4 v1.18.0 SITL, one instance per drone (1–10), in lockstep with Gazebo.
  The only change is one SITL-only patch for sensor-failure injection and a realistic GNSS model.
  The estimator, control and failsafe code are stock.
- **A real place.** swissALTI3D terrain (2 m), SWISSIMAGE texture, swissBUILDINGS3D roofs, OSM
  forests, roads, rail and power lines with sagging wires. PX4's GPS matches Gazebo's truth to
  within 1.5 cm horizontally, and the terrain matches the DEM to within 9 cm at the survey points.
- **Swarm autonomy.** A Python reference stack (`autonomy/`): area partitioning, boustrophedon
  lanes with photo overlap, layered transit heights, separation keeping, OctoMap mapping at
  0.5 m, geo-tagged photos and lane re-allocation within a second of a failure.
- **A hostile world on demand.** Dryden turbulence, gusts, rain, fog and low light (on the sensors),
  GNSS noise and loss, IMU, baro, mag, camera and LiDAR faults, motor loss, a battery model with
  voltage sag, and a radio with loss, latency, jitter, range and bandwidth limits. All of it goes
  through one service (`/swarm/inject`), the dashboard or a scenario file.
- **A ground station that looks like one.** Live 2D map and 3D point-cloud view, telemetry cards,
  camera feed, event log, critical banner, pre-flight checklist, mission planner, failure panel,
  debrief card, presenter mode for projectors, and replay of any recorded run.
- **Measured, not claimed.** Every phase has an acceptance table (`docs/STATE.md`), every run
  writes `metrics.json` (coverage, map quality against the world meshes, separation, near-misses,
  recovery time), and a batch runner produces comparison reports. 19 of 19 batch missions passed.

## Screenshots

| | |
|---|---|
| ![Dashboard, dark theme](docs/media/dashboard_dark.png) | ![Dashboard, light theme](docs/media/dashboard_light.png) |
| **2D map.** The six lanes, the map growing in height colours, photo footprints, trails, wind and the critical banner. | **Light theme.** The same screen for bright rooms (T toggles it). |
| ![3D view](docs/media/3d_dark.png) | ![Pre-flight checklist](docs/media/checklist_dark.png) |
| **3D view.** The merged OctoMap from every drone, coloured by height. | **Pre-flight checklist.** Eleven checks on live telemetry, and only then the start. |
| ![Mission debrief](docs/media/debrief_dark.png) | ![Gazebo world](docs/screenshots/phase3/gz_full_overview_from_south.png) |
| **Debrief.** Coverage, flight time, drones home, closest pair, photos and critical events. | **Gazebo Harmonic.** Langnau from the south: terrain, imagery, 3D buildings and forests. |

## Architecture

```mermaid
flowchart LR
  subgraph GZ["Gazebo Harmonic: Langnau world (swisstopo + OSM)"]
    PHY["Physics, wind, gusts, turbulence"]
    SEN["Cameras, LiDAR, IMU, GNSS"]
  end
  subgraph PX4["PX4 v1.18 SITL × N"]
    FC1["drone_1 firmware"]
    FCN["drone_N firmware"]
  end
  subgraph ROS["ROS 2 Jazzy"]
    AG["Autonomy agent per drone<br/>lanes, separation, re-allocation"]
    MAP["OctoMap mapper + geo-tagged photos"]
    RADIO["Radio relay<br/>loss, latency, jitter, range"]
    ENV["Environment manager<br/>/swarm/inject: weather and failures"]
    GCS["Ground station node<br/>mission, coverage, map preview"]
    BAT["Battery model"]
  end
  BR["foxglove_bridge<br/>WebSocket :8765"]
  DASH["Next.js dashboard :3000<br/>2D map, 3D view, cards, checklist, replay"]

  GZ <-- "gz-transport (lockstep)" --> PX4
  PX4 <-- "uXRCE-DDS (/drone_k/fmu/...)" --> AG
  SEN -- "ros_gz_bridge" --> MAP
  AG <-- "radio/tx, radio/rx" --> RADIO
  ENV --> GZ
  ENV --> PX4
  BAT --> PX4
  AG --> GCS
  MAP --> GCS
  GCS --> BR
  ENV --> BR
  BR <--> DASH
```

**Isolation rule:** a drone's software may use only its own namespace (`/drone_k/...`), its own
sensors and the radio. Every run checks this automatically, so the autonomy is honest about what a
real drone would know. The full topic, frame and QoS reference is in
[`docs/INTERFACE.md`](docs/INTERFACE.md).

## Results

All numbers come from `docs/STATE.md`, which has every phase's acceptance table, and from the run
logs it cites. 6 drones, "lite" sensor mode, on one PC (RTX 3070, WSL2) unless stated.

| Phase | What was built | Key result |
|---|---|---|
| 1 Environment | PX4 SITL + Gazebo + ROS 2 in WSL2 with a GPU | hover test 3/3; real-time factor 1.0 with camera + 3D LiDAR |
| 2 Multi-drone | N drones from one setting; sensors; first dashboard | 6/6 take off, hover, land; hover RMS 0.031–0.038 m; sensor noise within 12 % of configured |
| 3 World | Langnau from swisstopo + OSM, full and lite | PX4 GPS vs truth ≤ 0.015 m horizontal; terrain vs DEM ≤ 0.091 m; RTF 0.95 with 6 drones |
| 4 Weather, failures, radio | wind/gusts/Dryden, 18 failure cases, battery, radio | hover error 0.04 → 0.94 m RMS in wind; radio within 10 % of configured on 9/9 tests |
| 5 Autonomy | partition, lanes, OctoMap, photos, re-allocation | 100 % coverage with and without a failure; closest pair 8.4 m (target 8 m) |
| 6 Dashboard | full ground station, replay, presenter mode | automated layout, contrast and feature checks on every view, size, theme and mode; 31–32 fps at 1080p |
| 7 Scenarios and batch | scenario files, randomization, metrics, batch reports | 19/19 missions passed (10 randomized + 3 showcases × 3); 0 collisions |
| 8 Sim to real | staged plan for real PX4 quadcopters | companion computer, DDS link, calibration, failsafes, regulations ([SIM_TO_REAL.md](docs/SIM_TO_REAL.md)) |

**Signature demo** (`./demo.sh`, checked 3 times end to end): checklist → six take off → 200 × 210 m
survey in six lanes → wind rises to 6 m/s → drone 3's battery goes critical and PX4 lands it → its
lanes are re-allocated in about 0.5 s → debrief. Result: 100 % coverage, 5 of 6 landed, closest
pair 8.0–8.7 m, 115–116 photos.

**Batch, randomized surveys** (`docs/phase7_batch.md`, 10 runs, random area, height, wind, failures,
payload, GNSS and radio):

| Metric | Mean (min–max) |
|---|---|
| Coverage | 100 % (100–100) |
| Map quality Q (completeness × accuracy × (1 − ghosts)) | 0.38 (0.20–0.56) |
| Mission time | 425 s (350–518) |
| Collisions | 0 |

**Benchmark** (Langnau, headless, drones at rest, every sensor bridged and read):

| Drones | Mode | Real-time factor | CPU | RAM | GPU | VRAM |
|---|---|---|---|---|---|---|
| 1 | lite | 1.00 | 1.6 % | 2.5 GB | 12 % | 2.2 GB |
| 6 | lite | 0.95 | 15.4 % | 3.1 GB | 35 % | 2.3 GB |
| 1 | full | 1.00 | 3.2 % | 3.3 GB | 37 % | 2.4 GB |
| 6 | full | 0.57 | 17.3 % | 4.3 GB | 42 % | 2.7 GB |

**Findings that were not quietly fixed.** GNSS noise spoils the shared map: Q falls from about
0.6 with no noise to 0.1–0.4 at 1 m or more, because each drone places its scans with its own noisy
estimate. With 1–1.4 m of GNSS noise the closest pair came to 3.8–4.7 m against an 8 m separation
target. The cure on real hardware is RTK or map-to-map alignment (see `docs/SIM_TO_REAL.md` §6).

## Quick start

Tested on Windows 11 with WSL2 Ubuntu 24.04 and an NVIDIA GPU. Native Ubuntu 24.04 should work
too (skip step 1).

1. **Windows side:** WSL2, GPU driver and port forwarding, see [`docs/SETUP_WINDOWS.md`](docs/SETUP_WINDOWS.md).
2. **Inside Ubuntu 24.04:**
   ```bash
   git clone https://github.com/ali-saadi111/drones-swarm-.git swarmsim && cd swarmsim
   git lfs install && git lfs pull          # the recorded demo run (30 MB)
   ./setup/bootstrap.sh                      # ROS 2 Jazzy, Gazebo, PX4 + uXRCE-DDS at pinned versions
   ./setup/verify_setup.sh
   tools/build_px4.sh && tools/build_ws.sh   # PX4 SITL (with the SITL-only patch) + ROS 2 workspace
   tools/fetch_world_data.py langnau && tools/build_world.py langnau   # swisstopo + OSM, not in git
   (cd dashboard && npm ci && npm run build)
   ```
3. **Run it:**

   | Command | What it does |
   |---|---|
   | `./demo.sh --replay` | the recorded signature run in the dashboard, no simulator needed |
   | `./demo.sh` | the live signature demo: checklist, take-off, survey, wind, a battery failure, debrief (about 7 min) |
   | `./demo.sh --gazebo` | the same with the Gazebo window, set up for a projector |
   | `./demo.sh --draw` | the swarm waits; draw your own survey area in the dashboard (N) and start it |
   | `./launch.sh scenarios/<name>.yaml` | any scenario, headless, recorded and scored |
   | `tools/batch.sh scenarios/a.yaml scenarios/b.yaml:3` | an unattended batch with a comparison report |
   | `tools/replay.sh logs/swarm/<run>/bag` | any recorded run, with a scrubber |

   Open **http://localhost:3000** (from Windows too). Optional satellite basemap: put
   `NEXT_PUBLIC_MAPBOX_TOKEN` in `dashboard/.env.local`, which is git-ignored. Without a token the
   dashboard uses its own labelled fallback map built from the world's imagery.

**Keys:** `1`–`9` select a drone · `F` follow · `M` 2D/3D · `Space` pause the simulation · `P` presenter
mode · `T` theme · `+`/`−` size · `N` mission · `S` scenario · `C` checklist · `D` debrief · `?` help.

Every run writes `logs/swarm/<time>/`: a log per process, a flight log per drone (PX4 state +
Gazebo truth), the agents' events, the map (`map.bt`), the photos, a ROS 2 bag and `metrics.json`.

## Repository layout

```
autonomy/            reference swarm autonomy (agents, mapper) and ground station; missions/*.yaml
config/              swarm size, sensor modes and noise, Gazebo GUI layouts
dashboard/           Next.js ground station (src/), Playwright checks and screenshot scripts (scripts/)
docs/                state, interface, decisions, versions, sim-vs-reality, sim-to-real, results
models/              drone model with sensors (x500 + camera + LiDAR)
patches/px4/         the one SITL-only PX4 patch (failure injection, GNSS model)
ros2_ws/src/         environment manager, sensor effects, battery, radio relay, replay, bringup
scenarios/           scenario files (world, drones, weather, failures, mission, seed, randomization)
setup/               bootstrap and verification for a fresh Ubuntu 24.04
tools/               launchers, world builder, metrics, map quality, batch runner, phase checks, video
worlds/              world definitions (langnau.yaml); generated SDF goes to worlds/generated/
bags/demo/           the recorded signature run (Git LFS)
```

## Extending

- **A new world:** copy `worlds/langnau.yaml`, set the anchor, size and launch site, then
  `tools/fetch_world_data.py <name>`, `tools/frame_world.py <name> --write` and
  `tools/build_world.py <name>`. Use it with `world: <name>` in a scenario.
- **A new scenario:** a YAML file in `scenarios/` (every key is in `scenarios/README.md`). Add
  `randomize:` ranges for domain randomization and `repeat:` for batches.
- **Your own autonomy:** replace or sit next to `autonomy/swarmsim_autonomy`. Keep to your drone's
  namespace and the radio (`docs/INTERFACE.md`, "Swapping in your own autonomy"). The isolation
  check will tell you if you don't.
- **A new failure or weather effect:** `ros2_ws/src/swarmsim_env` (`env_manager` is the single
  control point), then document it in `docs/FAILURES.md`.

## Honest limitations

swarmsim is a test bench, not a promise that real drones behave the same way. Every approximation
is listed in [`docs/SIM_VS_REALITY.md`](docs/SIM_VS_REALITY.md), with its severity:

- Foliage is solid and glass is opaque, so LiDAR and cameras have an easier time than in reality.
- The radio is a statistical model. It has no terrain shadowing or correlated fading.
- Rain, fog and darkness affect only the sensor images, not the airframe.
- Below a real-time factor of 1 the whole simulation slows down in lockstep, so autonomy that is
  too slow for real time can still look fine. Every run reports its real-time factor.
- Nothing here has flown real hardware. [`docs/SIM_TO_REAL.md`](docs/SIM_TO_REAL.md) is the staged
  plan for doing it safely, including the regulations checklist.

## Documentation

| Document | Contents |
|---|---|
| [`docs/STATE.md`](docs/STATE.md) | what works, what was measured (every phase's acceptance table), what is unverified |
| [`docs/INTERFACE.md`](docs/INTERFACE.md) | every topic, frame and rule between the sim, PX4, the autonomy and the dashboard |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | design decisions and why (D-001 …) |
| [`docs/VERSIONS.md`](docs/VERSIONS.md) | pinned versions and why |
| [`docs/SIM_VS_REALITY.md`](docs/SIM_VS_REALITY.md) | every approximation the simulator makes |
| [`docs/SIM_TO_REAL.md`](docs/SIM_TO_REAL.md) | moving the autonomy onto real PX4 quadcopters, in stages |
| [`docs/DASHBOARD.md`](docs/DASHBOARD.md) | the ground station: panels, keys, replay, Mapbox terms |
| [`docs/FAILURES.md`](docs/FAILURES.md) | what each injected failure does |
| [`docs/phase5_results.md`](docs/phase5_results.md), [`docs/phase7_batch.md`](docs/phase7_batch.md) | measured results of the autonomy and the batch |
| [`docs/PROJECTOR_CHECK.md`](docs/PROJECTOR_CHECK.md) | a five-minute check before showing the demo |

## Data and credits

- Terrain (swissALTI3D), imagery (SWISSIMAGE) and buildings (swissBUILDINGS3D 3.0) © swisstopo,
  free geodata (OGD), attribution required.
- Roads, forests, rail and power lines © OpenStreetMap contributors, available under the
  [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/).
- The raw and derived geodata are not in this repository. `tools/fetch_world_data.py` downloads
  them. The screenshots, the video and the demo recording show views derived from them.
- Built on [PX4](https://px4.io), [Gazebo](https://gazebosim.org), [ROS 2](https://docs.ros.org),
  [eProsima Micro XRCE-DDS](https://github.com/eProsima/Micro-XRCE-DDS-Agent),
  [foxglove_bridge](https://github.com/foxglove/ros-foxglove-bridge), [OctoMap](https://octomap.github.io),
  [Next.js](https://nextjs.org) and [three.js](https://threejs.org). Fonts: Inter and IBM Plex Mono
  (SIL Open Font License), self-hosted.

## License

To be decided. Until a license is added, all rights are reserved by the author.
