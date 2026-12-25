# Decisions

Every choice the brief does not dictate. Format: choice, alternatives, reason.
Hard-to-reverse ones are marked **[review]** and listed under "Review me" in `STATE.md`.

---

### D-001 Version set **[review]**
- **Choice:** Ubuntu 24.04 + ROS 2 Jazzy + Gazebo Harmonic + PX4 v1.18.0 (+ px4_msgs v1.18.0,
  Micro XRCE-DDS Agent v2.4.3).
- **Alternatives:** (a) Ubuntu 22.04 + Humble + Harmonic, as PX4's ROS 2 guide literally says;
  (b) Ubuntu 26.04 + Lyrical + Jetty.
- **Reason:** (a) is a pairing Gazebo marks "use with caution", and Humble is end of life on
  2027-05-31. (b) runs on 26.04, which PX4 v1.18 does not support yet. 24.04 is PX4's CI target
  and Jazzy + Harmonic is Gazebo's recommended pair. Full evidence in `VERSIONS.md`.

### D-002 Repo layout **[review]**
- **Choice:** one monorepo, `swarmsim/`:
  ```
  setup/        bootstrap.sh, verify_setup.sh, env.sh
  config/       machine profile, lite/full modes, sensor and noise settings
  worlds/       world definitions (YAML) -> worlds/generated/ (SDF, built, git-ignored)
  models/       Gazebo models derived from PX4's stock x500
  scenarios/    scenario YAML files (world, drones, weather, failures, mission, seed)
  ros2_ws/src/  simulator-side ROS 2 packages (bringup, wind, faults, comms relay, sensors, metrics)
  autonomy/     reference autonomy packages, kept apart so you can swap in your own
  dashboard/    Next.js + TypeScript mission-control app
  tools/        DEM/building import, benchmarks, batch runner, reports
  tests/        system tests (incl. the "no cross-drone subscriptions" check)
  bags/         recorded runs (git-ignored, except the LFS demo bag)
  external/     PX4-Autopilot and the XRCE agent sources (git-ignored, pinned by bootstrap)
  docs/         STATE, VERSIONS, DECISIONS, INTERFACE, SIM_VS_REALITY, SIM_TO_REAL, ...
  ```
- **Alternatives:** PX4 as a git submodule; separate repos for dashboard and simulator.
- **Reason:** one clone, one `STATE.md`, one commit per phase. PX4 is cloned at a pinned tag by
  `bootstrap.sh` rather than as a submodule, because its recursive submodules make our repo
  slow to clone and easy to break; the tag is recorded in `VERSIONS.md` and checked by
  `verify_setup.sh`. `autonomy/` sits outside `ros2_ws/src` (it is added to the colcon build
  path) so the simulator/autonomy boundary is visible in the tree.

### D-003 PX4 setup with `ubuntu.sh --no-nuttx`
- **Choice:** run PX4's own setup script, skipping the NuttX (flight hardware) toolchain.
- **Alternatives:** install Gazebo and PX4 deps by hand; PX4's Docker images.
- **Reason:** the official script installs exactly the Gazebo version PX4 is tested with. We only
  build SITL, so the ARM compiler is dead weight. Docker stays the Phase 1 fallback.

### D-004 Gazebo binaries: OSRF `gz-harmonic` and the Jazzy `ros_gz` vendor packages together
- **Choice:** PX4's script installs `gz-harmonic` from packages.osrfoundation.org; ROS's
  `ros-jazzy-ros-gz` brings Harmonic through ROS vendor packages.
- **Alternatives:** build `ros_gz` from source against the OSRF install.
- **Reason:** both are Harmonic, so the transport layer matches. Risk: two copies of the gz
  libraries on disk. Phase 1 checks the bridge actually exchanges messages with PX4's Gazebo;
  if not, we build `ros_gz` from source (no sudo needed).

### D-005 Micro XRCE-DDS Agent from source, v2.4.3
- **Choice:** build the exact tag PX4's guide names, in a clean environment, installed to `/usr/local`.
- **Alternatives:** the snap package; the agent as a ROS 2 package in our workspace.
- **Reason:** matches PX4 docs exactly. Building without ROS sourced avoids a Fast DDS version clash.

### D-006 Dashboard WebSocket bridge: foxglove_bridge (decided 2026-12-10)  **[review]**
- **Choice:** `foxglove_bridge` 3.6.3, port 8765, topic whitelist `^/swarm/.*`, `^/dash/.*`,
  `^/clock$` (raw sensor topics are never offered). Clients must speak subprotocol
  `foxglove.sdk.v1` (3.x refuses `foxglove.websocket.v1` with HTTP 400); the message format is
  the one `@foxglove/ws-protocol` implements.
- **Measured** (`tools/bridge_compare.sh`, 6 drones, lite, 30 s each, Node client subscribed to
  telemetry + 6 images + 6 clouds; logs/bridge/):

  | Load | Bridge | Delivered msgs/s (tel / img / cloud) | MB/s | Bridge CPU (1 core) |
  |---|---|---|---|---|
  | dashboard (2 Hz, 2048 pts, 320 px) | foxglove (CDR) | 3.8 / 11.1 / 9.6 | 0.27 | 12 % |
  | | rosbridge CBOR | 3.9 / 11.0 / 9.6 | 0.27 | 3.7 % |
  | | rosbridge JSON | 3.7 / 11.0 / 9.7 | 0.37 | 5.6 % |
  | stress (5 Hz, whole clouds, 640 px) | foxglove (CDR) | 3.7 / 27.2 / 27.2 | 1.53 | 11 % |
  | | rosbridge CBOR | 3.9 / 25.8 / 23.0 | 1.32 | 5.7 % |

- **Reason:** under the stress load foxglove delivered every message while rosbridge dropped
  ~16 % of point clouds and ~5 % of images; payloads stay binary CDR end to end (no re-encode,
  no base64: JSON costs +36 % bytes). Cost: foxglove_bridge idles at ~8 % of one core even with
  no client (rosbridge is cheaper per byte at this scale). Both are fine at dashboard load.
- **Server-side throttling** (`dashboard_feed` node): telemetry JSON 4 Hz; camera → 320 px JPEG
  q70 at 2 Hz; LiDAR → ≤ 2048 points xyz at 2 Hz; raw frames received serialized and only the
  forwarded ones decoded.

### D-007 WSL networking: NAT (default)
- **Choice:** keep NAT + localhost forwarding.
- **Alternatives:** `networkingMode=mirrored`.
- **Reason:** all ROS 2/DDS traffic stays inside WSL; the only cross-boundary traffic is the
  browser reaching the dashboard, which localhost forwarding handles. Mirrored mode would be
  needed only if DDS had to reach Windows or the LAN, which nothing here requires.

### D-008 Node.js via nvm, Node 24 LTS
- **Choice:** nvm in user space.
- **Alternatives:** NodeSource apt repo; Ubuntu's apt `nodejs`.
- **Reason:** Ubuntu 24.04's apt Node is too old for current Next.js; nvm needs no extra apt repo.

### D-009 DDS socket buffers raised system-wide
- **Choice:** `/etc/sysctl.d/60-swarmsim-dds.conf` raises UDP buffer limits.
- **Reason:** large point clouds and images otherwise drop on loopback under load, which would
  look like sensor rate failures that are really OS defaults.

### D-010 ROS 2 discovery limited to localhost, domain 42
- **Choice:** `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`, `ROS_DOMAIN_ID=42` in `setup/env.sh`.
- **Reason:** a demo venue network must never see, or inject into, the swarm's traffic.

## Data sources and licences
Read on 2026-12-10. Raw downloads live in `data/<world>/raw/` (git-ignored, re-fetched by
`tools/fetch_world_data.py`); only scripts and the small YAML are committed. Generated worlds
(`worlds/generated/`) and dashboard basemaps are built from them and also not committed.

| Data | Product, version used | Source (API) | Licence / terms |
|---|---|---|---|
| Terrain | swissALTI3D, 2 m GeoTIFF, survey 2019 tiles | swisstopo STAC `ch.swisstopo.swissalti3d` | swisstopo OGD terms |
| Imagery | SWISSIMAGE 10 cm product, 2 m asset, newest per tile | STAC `ch.swisstopo.swissimage-dop10` | swisstopo OGD terms |
| Buildings | swissBUILDINGS3D 3.0 (2021), `Building_solid` | STAC `ch.swisstopo.swissbuildings3d_3_0` | swisstopo OGD terms |
| Roads, rail, trees, forest, power, lamps | OpenStreetMap, fetched 2026-12-10 | Overpass API | ODbL 1.0 |

**swisstopo** ([terms of use for free geodata, OGD](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices),
and the [FSDI general terms](https://www.geo.admin.ch/en/general-terms-of-use-fsdi)): the data
"may be used, distributed and made accessible", may be "enriched and processed and also used
commercially"; "A reference to the source is mandatory", e.g. "©swisstopo" or "Federal Office of
Topography swisstopo". The page adds that swissALTI3D (with Regio and swissEO) needs "a different
source reference", worded in the product documentation; that documentation is German/French only
and I did not find the wording, so we use "© swisstopo" for now (**Needs your eyes**, STATE.md).
Fair use of the download services; no registration.
**OpenStreetMap** ([copyright](https://www.openstreetmap.org/copyright)): ODbL; credit
"© OpenStreetMap contributors" and make clear the data is under the Open Database License. A
world built from OSM is a derived database: if we publish it, it must stay under ODbL.
**Attribution text used** (dashboard map, world SDF header): "Terrain, imagery, buildings:
© swisstopo · Roads, trees, power lines: © OpenStreetMap contributors (ODbL)".

---
## Section 0 defaults (you said "do what's recommended", 2026-12-09). Each is **[review]**.

### D-011 CPU / RAM: measured, not assumed
- **Choice:** `setup/make_wslconfig.ps1` reads the real logical-processor count and RAM on
  Windows and writes `.wslconfig` with: memory = RAM − 8 GB (min 8 GB), processors = logical − 2
  (min 4), swap 16 GB. Swarm-size limits come from Phase 2 benchmarks, not from a guess.
- **Alternatives:** assume a typical 3070 Ti laptop (8 cores / 16 threads, 32 GB).
- **Reason:** the real numbers are one command away; guessing would bias every benchmark.

### D-012 World anchor: edge of Langnau im Emmental, Switzerland (≈ 46.939 N, 7.787 E), 1.5 km × 1.5 km
- **Choice:** a small town whose built-up edge meets hilly farmland, forest lines and river
  terrain, matching the "urban block next to open countryside" brief. Exact centre is
  re-framed in Phase 3 from the data so the square holds both halves (it may move a few hundred
  metres; coordinates above are approximate and verified in Phase 3).
- **Data:** swisstopo swissALTI3D (2 m DEM) and swissBUILDINGS3D, free under swisstopo's open
  government data terms with attribution; fallback anywhere in the world: Copernicus GLO-30 DEM +
  OpenStreetMap buildings (ODbL). Licences are re-read and quoted in Phase 3.
- **Alternatives:** a Dutch site (AHN/BAG, CC0, but flat, so a weak terrain test); a US site
  (USGS 3DEP, public domain).
- **Reason:** real relief + mixed land use + high-quality open data. Changing the anchor later is
  one config value plus a world rebuild.

### D-013 Where Claude Code runs: Windows (Remote Control), calling `wsl.exe`
- **Choice:** the Remote Control session runs on Windows and runs Linux commands with
  `wsl.exe -d Ubuntu-24.04 -- bash -lc '...'`. The repo still lives at `~/dev/swarmsim` inside WSL.
- **Reason:** that is the session already connected to your machine. Moving Claude Code inside
  WSL later changes nothing in the repo.

### D-014 Projector: 1920×1080, 16:9, dim room → dark theme by default
- **Reason:** the most common native resolution for current projectors; dim rooms are the norm
  for projected demos. 1280×720 is tested as the brief requires. Light theme is one key (`T`).
  Correct these with `docs/PROJECTOR_CHECK.md` on the real projector.

### D-015 Screens: projector mirrors the laptop
- **Reason:** the brief says the terminal is on the projector too, which only holds when mirrored.
  The laptop panel is therefore also 1920×1080 for layout purposes.

---
## Phase 1 (2026-12-10)

### D-016 SITL runs with `NAV_DLL_ACT=0` (no ground-station-loss failsafe)
- **Choice:** `config/px4_sitl_params.txt` sets `NAV_DLL_ACT 0` after boot through PX4's own
  `px4-param` client. Every name in that file is checked against the pinned build's
  `parameters.xml` before it is set; an unknown name stops the run.
- **Alternatives:** run QGroundControl or a MAVLink heartbeat just to satisfy the check; edit
  PX4's airframe file.
- **Reason:** PX4's `4001_gz_x500` airframe sets `NAV_DLL_ACT=2`, and with that PX4 refuses to
  arm ("Preflight Fail: No connection to the GCS"). In this system the ROS 2 autonomy commands
  the vehicle; there is no GCS. A fake heartbeat would hide the same thing less honestly, and
  editing PX4's tree would be lost on every re-clone. Link loss is modelled by our comms layer in
  Phase 4; see `SIM_VS_REALITY.md` #5.
- **Revisited in Phase 4 (kept):** the failsafe that matters for ROS 2 autonomy is not the GCS
  link but the offboard stream: `COM_OF_LOSS_T` (default 1.0 s) then `COM_OBL_RC_ACT` (default 0,
  Position mode, which needs RC; with no RC PX4's failsafe framework falls back to a mode it can
  fly). Both are left at PX4 defaults. Radio loss between drones (our relay) never touches the
  companion-to-PX4 link, which is on board in reality too, so it cannot trigger either failsafe.
  Not yet measured: what PX4 does when the companion process dies mid-flight (Phase 5 `failed`
  handling assumes PX4's own failsafe takes the vehicle). Related finding: `CA_FAILURE_MODE`
  default 0 means PX4 ignores an injected motor failure (`docs/FAILURES.md`).

### D-017 GPU gate: sensor load, thresholds, and which rate counts
- **Choice:** test model `models/x500_sensors` = stock `x500` included unchanged + RGB camera
  1280×720 @ 30 Hz + 3D GPU LiDAR 16 ch × 1024 samples, 360°, 10 Hz, 100 m (`config/sensors.yaml`).
  Gate: RTF ≥ 0.8, each sensor's **wall-clock** rate ≥ 80 % of target, and the Gazebo process's
  own GL renderer (Ogre log) must be the NVIDIA D3D12 adapter. The vehicle sits on the ground
  for the measurement.
- **Reason:** wall-clock rate is what the dashboard and any real-time consumer see; sim-time rate
  is recorded too, to tell "sensor skips frames" apart from "world runs slow".
- **Result:** go, with the GUI and headless (`STATE.md`). Fallback (lower sensor load, headless)
  not needed.

### D-018 px4_msgs cloned by `tools/build_ws.sh`, not committed
- **Choice:** `ros2_ws/src/px4_msgs` is git-ignored; `tools/build_ws.sh` clones tag `v1.18.0` and
  refuses any other tag.
- **Reason:** same as PX4 itself (D-002): upstream source pinned by tag, not copied into our history.

### D-019 Launch scripts own process groups and sweep leftovers
- **Choice:** `tools/sim_common.sh` starts every process (agent, PX4 and the Gazebo it spawns,
  bridges) with `setsid`, kills each process group on exit or Ctrl-C, then kills anything
  still matching our patterns, and does the same sweep *before* starting. It also deletes
  PX4's saved `parameters.bson` / `dataman` so every run starts from airframe defaults.
- **Alternatives:** `ros2 launch` alone (it does not own the Gazebo processes PX4 forks);
  relying on `pkill` only.
- **Reason:** reruns must never collide with a previous (possibly crashed) run.

### D-020 Mesa D3D12 driver forced with `GALLIUM_DRIVER=d3d12`
- **Choice:** `setup/env.sh` exports it next to `MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA`.
- **Reason:** Ubuntu 24.04's current Mesa (25.2.8) falls back to `llvmpipe` (CPU rendering)
  under WSLg unless asked. With it, `glxinfo` and the Gazebo process both report
  `D3D12 (NVIDIA GeForce RTX 3070)`, OpenGL 4.6.

### D-021 ROS 2 Python nodes ignore ~/.local site-packages (`PYTHONNOUSERSITE=1`)
- **Choice:** `tools/sim_common.sh` exports `PYTHONNOUSERSITE=1` for everything it starts.
- **Reason:** PX4's `ubuntu.sh` put numpy 2.x in `~/.local`, which breaks Ubuntu's OpenCV
  (`import cv2` fails: built against numpy 1.x). With the flag our nodes use the system numpy
  1.26.4 + cv2 4.6.0; PX4's own build tools (run outside these scripts) keep their numpy.

### D-022 Camera noise: config holds the real pixel stddev, the generator converts it
- **Finding (measured):** Gazebo Harmonic's ogre2 noise shader
  (`gz-rendering8 .../GLSL/gaussian_noise_fs.glsl`) adds `sign(z)·|z|^2.1` with `z ~ N(0, s)`,
  not `z` ("more consistent with ogre1.x"). So `<stddev>0.007</stddev>` gave ~0.0003 per
  pixel: invisible. Predicted stddev = 1.860·s^2.1; at s = 0.05 we measured 0.0035 (predicted
  0.0035).
- **Choice:** `config/sensors.yaml noise_stddev` is the stddev you get in the image (0.007 of full
  scale ≈ 1.8 grey levels); `tools/swarm_config.py camera_sdf_stddev()` writes
  `s = (0.007 / 1.860)^(1/2.1) = 0.0701` into the SDF. Measured: 0.0061–0.0062 on every drone
  (−12 %; the distribution is heavy-tailed and clipped at 0/255, so it reads a little low).
- **Note:** the noise is not Gaussian per pixel (heavier tails). Recorded in SIM_VS_REALITY #8.

### D-023 Default sensor mode `lite`; `full` only holds real time for one drone  **[review]**
- **Measured** (`tools/bench.sh`, headless, every sensor bridged and read; STATE.md table):
  6 drones lite: RTF 0.92, cameras ≥ 0.85 and LiDAR ≥ 0.92 of rate (wall); full: 1 drone holds
  (RTF 1.0), 4 drones RTF 0.94 but cameras fall to 0.65–0.70, 6 drones RTF 0.63.
- **Why:** GPU use stays ~41 % and CPU ~20 %: the limit is Gazebo's serial render + read-back of
  every camera/LiDAR through WSL's GL→D3D12 translation, not raw GPU or CPU.
- **Choice:** `config/swarm.yaml sensor_mode: lite` (640×360 @ 15 Hz camera, 16×512 @ 5 Hz
  LiDAR) so a 6-drone demo runs in real time with all sensors on spec. `full` stays one flag
  away (`tools/swarm.sh --mode full`) and is not hidden: in full mode with 6 drones everything is
  correct in *sim time* (lockstep), it just runs at 0.63× wall clock.
- **Tried:** Vulkan backend (`--render-engine-api-backend vulkan`): WSL has no hardware Vulkan
  driver (only llvmpipe), so no. Likely real fix: native Linux on this PC, or fewer cameras per
  GPU. Not lowered silently anywhere else.

### D-024 One uXRCE-DDS agent for the whole swarm
- **Choice:** one `MicroXRCEAgent udp4 -p 8888`; every PX4 instance connects to it with its own
  client key (`UXRCE_DDS_KEY = instance + 1`, set by PX4's rcS) and namespace `/drone_k`
  (`PX4_UXRCE_DDS_NS`). Each PX4 runs in its own working dir `rootfs/swarm/drone_k`.
- **Reason:** what PX4's multi-vehicle docs do; measured: 6 instances, all topics up in ≤ 15 s,
  agent ~10 % of one core.

### D-025 Swarm spawn: standalone Gazebo world, PX4 attaches to pre-spawned models
- **Choice:** `tools/swarm.sh` starts `gz sim -s` itself, spawns `drone_k` from generated SDFs
  through the world's `create` service, then starts each PX4 with `PX4_GZ_STANDALONE=1` and
  `PX4_GZ_MODEL_NAME=drone_k`.
- **Reason:** per-drone sensor topics (`/drone_k/camera/...`) need per-drone SDFs; PX4's own
  spawning would name models `x500_k` and share one topic name for every camera.

### D-026 World: Langnau square re-framed from the data; one anchor for Gazebo and PX4  **[review]**
- **Final centre:** 46.936753 N, 7.786329 E (LV95 2626476 / 1198465), ground 673.60 m (DEM).
  `tools/frame_world.py` searched +-600 m around D-012's point for the 1.5 km square whose 50 m
  cells are ~40 % built-up with the most relief: it moved 250 m south and 50 m west. The square
  holds the town on the Emme valley floor in its northern half and farmland, forest and hills
  (162 m of relief) in the south.
- **One anchor:** `worlds/langnau.yaml anchor` -> the world SDF's `<spherical_coordinates>`
  (lat, lon, elevation = DEM at the anchor, heading 0, ENU). PX4 v1.18 gets GPS from Gazebo's
  NavSat sensor (`GZBridge::navSatCallback`, which also takes the first fix as its local
  reference) and Commander sets home from GPS. `PX4_HOME_LAT/LON/ALT`, if set, make
  `px4-rc.gzsim` *move the Gazebo world origin* (`set_spherical_coordinates` service) away from
  our terrain, so `tools/swarm.sh` unsets them: the world SDF is the only source. Every drone's
  GPS and home therefore come from the one anchor; checked at 3 points (STATE.md).
- **Heights:** the DEM's orthometric height (LHN95, ~ above sea level) is Gazebo's `elevation`;
  PX4's gz bridge reports it as both MSL and ellipsoid altitude, so the ~49 m geoid offset is
  not modelled (SIM_VS_REALITY #15). Local frame: exact WGS84 ENU tangent plane at the anchor
  (`tools/worldlib.py`), which is what Gazebo's NavSat uses (verified: identical to < 1 mm).
  LV95 grid north differs from true north by ~0.25 deg here (3 m at 750 m), so data are
  converted point by point, not shifted.
- **Found:** gz-math 7's `SphericalCoordinates.spherical_from_local_position()` (the deprecated
  LOCAL frame) is off by 200-1600 m at our points; `position_transform(LOCAL2 -> SPHERICAL)` is
  right but returns radians. Tools must use LOCAL2 or our ECEF conversion.

### D-027 World builder: config -> merged static meshes, two detail levels
- **Choice:** `worlds/<name>.yaml` -> `tools/fetch_world_data.py` (STAC + Overpass) ->
  `tools/build_world.py` -> `worlds/generated/<name>/{full,lite}/world.sdf` + OBJ meshes merged
  per 300 m (full) / 750 m (lite) tile and per layer (terrain, walls, roofs, trunks, crowns, poles,
  wires, roads, rail). New world = new YAML (+ `tools/frame_world.py` once to pick centre and
  points); no code change. Detail level follows `sensor_mode` (lite sensors -> lite world).
- **Full:** terrain mesh 3 m (DEM 2 m), real roof shapes from swissBUILDINGS3D solids,
  4756 trees (9 m forest spacing). **Lite:** terrain 6 m, buildings as oriented boxes to mid-roof,
  1229 trees (18 m spacing). Both keep power lines, rail contact wire, poles and street lamps
  (thin objects are a sensor test case). Nothing was capped in either level (world.json `dropped`
  is empty); every simplification is listed in world.json `simplified`.
- **Why merged meshes, not heightmap + per-object models:** thousands of models would be
  thousands of physics entities; a merged static mesh is one draw call and one collision shape
  per tile, and GPU LiDAR and cameras see meshes reliably (Gazebo's ogre2 heightmap is not
  guaranteed to be seen by GPU rays). Terrain is the collision surface; roads are visual ribbons.
- **Tree placement** is seeded (fixed), forest from OSM polygons; buildings from the data are not
  moved. Survey/launch spots are kept clear of trees and lamps.

### D-028 Wind: a Gazebo system plugin, Dryden turbulence per MIL-F-8785C
- **Choice:** `sim/gz_plugins/swarm_effects` (`libSwarmEffects.so`, model plugin
  `swarmsim::SwarmEffects` on every drone, built by `tools/build_px4.sh`). It applies forces in the
  physics step: body drag on `base_link` from the air-relative velocity (CdA 0.05 m² horizontal,
  0.10 m² vertical, rho 1.15 kg/m³ for ~500 m AMSL), plus the wind term of the rotor-drag model
  PX4's motor plugin already uses (rotorDrag x omega x in-plane air velocity, so the props see the
  wind, not just the body). Not a ROS-side wrench: a ROS wrench would arrive at ROS rate with
  ROS latency, not in lock-step with physics, and Gazebo Harmonic's own WindEffects system only
  pushes links with a linear velocity-difference force (no turbulence model, no rotor term).
- **Wind model:** steady wind given at 6.1 m (20 ft, the reference height of the standard), log
  profile below/above it with roughness z0 = 0.05 m. Turbulence: Dryden, low-altitude form of
  MIL-F-8785C (also MIL-HDBK-1797): L_w = h, L_u = L_v = h / (0.177 + 0.000823 h)^1.2,
  sigma_w = 0.1 W20, sigma_u = sigma_v = sigma_w / (0.177 + 0.000823 h)^0.4 (h in ft, >= 10 ft),
  W20 light 15 kt / moderate 30 kt / severe 45 kt. Filters discretised per step (u: first-order;
  v, w: the standard second-order form). Gusts: 1-cosine shape, commanded or random (Poisson).
  Seeded per drone, so runs repeat.
- **Also in the plugin:** reduced thrust per rotor (a counter-force along the rotor axis equal to
  (1-k) of that rotor's thrust, and the matching share of its drag moment).
- **Labelled limits:** no rotor inflow change with wind (the motor model's thrust only depends on
  rotor speed), no wind shadow of buildings or terrain, one wind field per world (turbulence is
  per drone). SIM_VS_REALITY #20.

### D-029 [review] PX4 patch: failure injection and a GNSS error model inside the gz bridge
- **Finding (source, then verified by effect, docs/FAILURES.md):** in v1.18.0 under Gazebo, the
  IMU, magnetometer, barometer and GPS that PX4 uses come from `GZBridge`, which does not read
  `failure_injection`. So `failure gps off` and the other sensor failures are accepted (acked) and
  change nothing. Motor and battery failures do work (commander / battery_simulator).
- **Choice:** one small patch, `patches/px4/0001-gz-bridge-failure-injection-gnss-model.patch`,
  applied by `tools/build_px4.sh` (idempotent; `--check` reports). In `GZBridge`: off / stuck for
  gyro, accel, mag, baro; off / stuck / wrong (a jump of `SIM_GPS_JUMP` m) for GPS; and a
  first-order Gauss-Markov position error (`SIM_GPS_HSTD`, `SIM_GPS_VSTD`, `SIM_GPS_TAU`) with
  eph/epv reported to match. All new parameters default to 0 = stock behaviour.
- **Scope (why it does not break "same firmware as the real drone"):** the patch touches only
  `src/modules/simulation/gz_bridge/` (GZBridge.cpp/.hpp, its parameters.yaml and CMakeLists.txt).
  That module is built only by the SITL boards (`boards/px4/sitl/*.px4board`,
  `CONFIG_MODULES_SIMULATION_GZ_BRIDGE=y`); no flight target compiles it. Estimator, controllers,
  commander/failsafe logic and drivers are untouched: they see the failures exactly as they would
  see a dead or frozen sensor on hardware. Any failure that would need flight code changed is done
  outside PX4 instead (motor loss: Gazebo plugin; reduced thrust: SwarmEffects). The matrix in
  docs/FAILURES.md shows stock PX4 and patched PX4 side by side. Needs your review.
- **Why patch PX4 rather than fake it on the ROS side:** the estimator must see the failure. A
  ROS-side fake could only change what our own nodes see.

### D-030 Battery: a separate pack model; PX4's own battery held full
- **Finding:** v1.18 SITL `battery_simulator` drains linearly with time to `SIM_BAT_MIN_PCT` and
  holds, whatever the load; `battery_status` is not a DDS input, so a ROS node cannot feed PX4.
- **Choice:** `swarmsim_env/battery_model.py` (custom, labelled): 4S 5 Ah LiPo as a Thevenin
  circuit (OCV(SOC) curve, R0 + R1||C1) drawing the power of the actual rotor speeds from Gazebo
  (ideal induced power / figure of merit 0.65 / drive efficiency 0.8, plus 12 W avionics). It
  publishes `/drone_k/sim/battery` and tells PX4 "battery empty" (failure injection) when the
  modelled pack reaches critical, so PX4's own low-battery failsafe runs. With `--env`, PX4's
  simulated battery is held at 100 % (`SIM_BAT_MIN_PCT 100`) so the two never disagree.
- **Labelled limits:** parameters are typical values, not a measured pack; no temperature, no
  ageing, no cell imbalance; PX4 only learns "empty", not the voltage curve. SIM_VS_REALITY #11.

### D-031 Comms: a relay node, statistical link model on true positions
- **Choice:** drones talk only through `/drone_k/radio/tx` -> `comms_relay` -> `/drone_j/radio/rx`.
  Per packet and receiver: loss = base loss combined with a logistic range loss (50 % at
  `range_m`, 100 % beyond `max_range_m`) on the TRUE distance from Gazebo; latency = fixed +
  normal jitter; a token bucket per sender caps bandwidth (packets queue up to 1 s, then drop);
  a drone's radio can be cut. Seeded RNG. Configured live through `/swarm/inject`.
- **Isolation rule** (tested by `tools/phase4_isolation.sh`): autonomy nodes run in their drone's
  namespace and may read only that drone's topics; the radio is the only way to another drone.
- **Labelled limits:** no terrain or building shadowing, multipath, interference or antenna
  pattern; the PX4 <-> companion link (DDS) is never degraded. SIM_VS_REALITY #21.

### D-032 Survey payload mount: nadir camera, push-broom LiDAR (Phase 5)
Mapping needs the camera looking down and a LiDAR that sees the ground. The mount is config, not
code: `config/sensors.yaml` `mounts` holds named sets, `tools/swarm.sh --mount survey` picks one
for the mappers (scouts keep the forward camera). `survey`: camera pitched 90° (optical axis
down, image width across the track), LiDAR rolled 90° so its 360° sweep is a vertical plane
across the track; its ±15° channel spread then lies along the track. Each forward step of the
drone sweeps a new strip of ground, buildings' sides and tree crowns (push-broom), the way survey
LiDARs are flown. `default` keeps the Phase 1–4 forward mounts. The mount is written into
`swarm.json` per drone and the mapper publishes it as `tf_static`.

### D-033 Survey partition and re-allocation (Phase 5)
Lanes: lawnmower lanes across the area, spacing = footprint width × (1 − sidelap), photos every
footprint length × (1 − overlap), footprint from the camera FOV at the survey height (formulas in
`plan.py`). Partition: lanes in across-track order cut into N contiguous blocks of near-equal
total length; drones sorted by the across-track position of their launch point take the blocks in
the same order. Chosen over Voronoi/k-means cells or round-robin lanes because contiguous strips
keep drones apart by construction (paths never cross; collision avoidance only matters in transit),
every drone computes the same partition from the same inputs, and lane-level work units make
re-allocation simple. Re-allocation: when a drone stops sending heartbeats for `lost_s`, or
reports `failed`/`rtl`/`landing`, the lowest-id live drone ("leader") gives each of its unfinished
lanes, one at a time, to the live drone with the earliest estimated finish (remaining lane length
+ transit to the lane end nearest its last planned point, over the survey speed); a lane cut short
is flown again in full. The leader broadcasts the allocation with a generation number; drones
adopt the highest generation from the current leader, so they agree even after lost packets. If
the leader itself fails, the next lowest id becomes leader and re-runs the hand-out for the drones
it sees as lost.

### D-034 Ground station, map resolution and take-off order (Phase 5)
Each mapper sends its own voxel-thinned LiDAR scans and transforms down to one ground-station
namespace `/gcs`, where a stock `octomap_server` merges them into a single map; the ground station
also builds the coverage raster from the photo notices and publishes a thinned preview for the
dashboard. The downlink is plain ROS 2, not the radio model (SIM_VS_REALITY #23): the radio is for
drone-to-drone coordination, and putting a point-cloud stream through it would measure the link,
not the autonomy. OctoMap resolution 0.5 m (`resolution_m` in the mission): measured on this PC
with 6 survey drones, octomap_server used 0.7–0.85 of a core and peaked at 1.5–1.7 GB RAM while the sim kept a
real-time factor of 0.9 (docs/phase5_results.md). A finer map was not tried in this phase.
Take-off: the launch grid (4 m) is tighter than the 8 m separation, so drones launched within the
separation of each other take off one after another, highest transit layer first, each staying
`sep` below such a neighbour until it levels off; transit layers are `separation_m` apart;
neighbouring landings happen one at a time. Without this the closest pair (3.97 m) was two drones
climbing side by side off the grid; turning home together from formation gave 3.2 m until returning drones changed height in place first.

### D-035 Fast DDS discovery range on one machine
With `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`, Fast DDS announces each participant only to a
small range of participant ports on 127.0.0.1. A Phase 5 run has more than ~32 ROS processes; two
that start late (drone_6's agent and mapper) then never discover each other, and the mapper took
no photos (coverage 80 % in the failure run). Reproduced with idle participants: 36 + a talker and
listener fail, 5 + the same work. `config/fastdds_localhost.xml` (loaded by `setup/env.sh`) keeps
discovery on 127.0.0.1 only, keeps shared memory, and widens the range to 200; 40 + talker/listener
then work. Anything started without `setup/env.sh` falls back to the narrow default.

### D-036 Replay from a ROS 2 bag through the same bridge (Phase 6)
Replay reuses the live path instead of a second data loader: `ros2 bag record` (MCAP) of the
dashboard topics (`DASH_RECORD=1`, point clouds left out: the map preview already carries the map),
and a small replay node (`swarmsim_bringup/replay`) that publishes the bag on the original topics
in real time, with `/replay/control` (play, pause, toggle, seek, rate) and `/replay/state` (4 Hz:
position, length, playing, marks pre-scanned from the event topics). The dashboard needs no replay
code beyond the scrubber and a history reset when the replay epoch changes. rosbag2's own player
was not used because a seek must also re-send every event up to that point and the latest
environment / sim state / map preview, so the panels are complete right after a jump.

### D-037 Space pauses the simulation, not only the view (Phase 6)
Brief: test whether pausing/resuming Gazebo trips PX4 failsafes or breaks lockstep; if so, pause
only the dashboard. `tools/phase6_pause_test.sh`: 2 drones hovering at 5 m for 60 s, Gazebo paused
for 19 s wall time in the middle (`gz service … WorldControl pause: true`), then resumed. Result
(logs/swarm/20261211-031314-n2-lite): no failsafe flags, nav states only 14/18/4 (offboard, then
land and auto-loiter as commanded), no gaps in sim time, hover error RMS 3 cm, both drones pass.
PX4 SITL runs in lockstep on Gazebo's clock, so a paused world simply stops time for it. Space
therefore pauses the world through `/swarm/sim_control` (`sim_control` node, gz WorldControl);
`/swarm/sim_state` tells the dashboard. While paused the dashboard doesn't age telemetry and raises
no status alerts (no data is expected), with 5 s of quiet after resuming. In replay, Space pauses
the replay. Re-checked live with 6 surveying drones (scripts/live_mission.mjs): sim time stopped,
resumed, mission continued.

### D-038 TypeScript 5.9 in the dashboard, ESLint with eslint-config-next (Phase 6)
The brief asks for lint. `eslint-config-next` 16.5 (typescript-eslint) does not support
TypeScript 7, and npm overrides did not reach the nested peer dependency, so the dashboard pins
`typescript` 5.9.3 (type-check unchanged: clean). Flat config `dashboard/eslint.config.mjs`
(core-web-vitals + typescript), `npm run lint` = `eslint src`. Installed with
`--legacy-peer-deps` like the rest of the dashboard.

### D-039 Scenario files resolve to fixed inputs; randomization is drawn, not run (Phase 7)
A scenario file (`scenarios/*.yaml` with a `mission:` key) names world, drones, spawn, mount,
mission (+ overrides), weather, scripted failures, radio, GNSS model, timeout, pass rules and a
seed; an optional `randomize:` block gives ranges (area, height, wind, failures, payload mass,
camera / LiDAR noise, battery capacity, GNSS noise, radio latency and loss).
`tools/scenario_gen.py` draws everything once, from `random.Random(seed * 1000 + index)`, and
writes the run's inputs (mission, timed events, per-drone variation, launch settings including
the Gazebo / wind / radio seeds) with sorted keys and fixed rounding. Nothing random is decided
while the run flies, so "same seed" means byte-identical input files, which `tools/phase7.sh gen`
and the batch report check with a byte compare. Outcomes are *not* identical: PX4, Gazebo and
ROS 2 are many processes with non-deterministic scheduling, and PX4 SITL's own GNSS noise has no
seed; the brief asks for identical inputs and the spread of outcomes, which the showcase × 3 runs
report. Payload mass is an extra link on the stock x500 (its own physics untouched, as for every drone model: tools/swarm_config.py);
battery capacity scales the pack of `battery_model` (D-030).

### D-040 Map quality = completeness × accuracy × (1 − ghosts) against the world meshes (Phase 7)
Truth is the meshes the world is built from, rasterised to a 1 m top-surface grid over the
mission area (wires left out: below the 0.5 m map resolution). The map is `map.bt` (OctoMap,
parsed directly), each cell taking its highest occupied voxel. Completeness = cells with any
voxel; accuracy = observed cells within 1 m (two voxels) of truth; ghosts = voxels more than 1 m
above the truth surface (things that are not there). A 2.5D score fits a nadir survey: walls under
roofs are not expected in the map. `tools/map_quality.py` documents the formula.

### D-041 What a run records (Phase 7)
`./launch.sh` records one ROS 2 bag per run (mcap, `RUN_DIR/bag`, never in git): every topic
except the raw Gazebo camera images and LiDAR clouds and the ground station's map
re-publications (OctoMap binary / full / marker / centres / projected map / cloud_in). With
those the first test bag reached 8.7 GB for one 8-minute run; without them about 0.1–0.5 GB. What
is dropped can be rebuilt: the mappers' thinned scans (`drone_k/map/scan`) are kept, the final map
is `map.bt`, photos are on disk. Runs with the dashboard record the dashboard topics instead.

### D-042 The signature demo is a scenario file plus a dashboard demo mode (section 11)
`./demo.sh` = `./launch.sh scenarios/signature.yaml --dashboard` and the browser opened at
`?demo=1`: presenter mode and the pre-flight checklist running by itself (again every 3 s until all
pass, then it closes after 6 s), so the beats follow the real system state instead of a script
of screens. Drones arm about 30 s after start, which leaves the checklist time before take-off.
The scenario is one lane per drone (200 m × 210 m at 45 m) so the showing stays near the brief's
3 minutes of flying plus the return; battery failure at 70 s after every drone is airborne ≈ 90 s
after take-off began, mid-lane for drone 3. Card "Mode" lines show tilt instead of "armed" while
airborne (beat 5: the drones lean into the wind). `--draw` uses the standby mission and the same
events (they wait for every drone to be airborne), `--replay` the recorded run from
`bags/demo/signature` (Git LFS, downsampled by `tools/bag_downsample.py`).

## D-043 Mapping only on a position PX4 vouches for (2026-12-11)
**Decision.** The mapper (`autonomy/.../mapper.py`) keeps a LiDAR scan or a photo only while
`vehicle_local_position` is fresh (< 0.5 s), `xy_valid` and `z_valid`, not `dead_reckoning`, and
`eph` ≤ `mapping.max_eph_m` (3 m), `epv` ≤ `mapping.max_epv_m` (5 m). On by default
(`mapping.require_valid_position: true` in the mission); dropped scans are counted (`gated=` in
the MAPPER log line).
**Why.** Until now only the agent's flight state stopped mapping. In the Phase 7 gps_radio runs
that happened to be enough (drone 4 gave up its lane 2 s before its estimate went invalid and
drifted 290 m), but other autonomy plugged in under the same interface would have mapped a
drifting drone. PX4's own validity flags are the right authority. It does not fix the map
quality loss from ordinary GNSS noise (Phase 7 findings in STATE.md): that needs RTK or
scan alignment.
**Measured.** gps_radio ×3 before/after: see STATE.md Phase 7.

## D-044 Wait for a failed neighbour before landing (2026-12-11)
**Decision.** A returning drone over its landing spot waits while a neighbour whose spot is
closer than the separation is in the state `failed` (PX4 flies it: failsafe return or land),
airborne and within 150 m of its own spot, at most 120 s (then it lands anyway: PX4 may be
holding that drone in place). Each wait is logged (`waiting to land`).
**Why.** Re-running gps_radio (2026-12-11), drone 4 regained GPS after its loss and PX4 flew it
home on its own; its spot is 4 m from drone 1's, and drone 1 was landing at that moment. The
two descended 0.6–1.0 m apart for ~15 s (closest 0.64 m, a collision by the metric). The
turn-taking rule for landing skipped failed drones, since they cannot be asked to wait.
**Real flights.** A 4 m launch grid is too tight for GNSS without RTK (two estimates 1–2 m off
can meet); see SIM_TO_REAL.md §4.

## D-045 Launch pads at least the separation apart (2026-12-11)
**Decision.** A scenario sets `pad_spacing_m`; the default is the mission's `separation_m`
(8 m). `tools/launch.sh` passes it to `tools/swarm.sh --pad-spacing`, and `tools/swarm_config.py`
re-spaces the world's launch grid around the same centre, 0.3 m above the terrain mesh (same
rule as `tools/build_world.py`). `tools/swarm.sh` on its own keeps the world's grid (Langnau:
4 m), so earlier tools and demos behave as before.
**Why.** At 4 m, two drones with 1–2 m GNSS error can aim at the same spot (D-044 incident);
the mission keeps 8 m between drones in the air, so the pads should not be tighter.
**Checked on Langnau.** 8 m grid (6 drones: 16 × 16 m) stays inside the builder's 30 m launch
keep-out: ground −1.9 to −2.6 m, height range under each drone's 3 m footprint ≤ 0.14 m, no
building, tree or pole within 6 m of any pad (world meshes). 10 m would also fit.
**Comparison.** Phase 7 runs (4 m) stay in `logs/batch/phase7/` and `docs/phase7_batch.md`.

## D-046 The signature demo starts only after the pre-flight checklist (2026-12-11)
**Decision.** `./demo.sh` launches with `tools/launch.sh --wait-start`: the ground station loads
the scenario's mission in standby, the six agents wait on their pads, and the dashboard
(`?demo=1`, presenter mode) runs the checklist, re-checking every 3 s, and publishes
`{cmd: start}` on `/gcs/mission_cmd` once all 11 checks pass. A start with no mission in it flies
the loaded mission. Supporting changes:
- `env_manager` re-sends `/swarm/env_state` every 2 s (a late subscriber missed the one latched
  sample and the checklist, and so the demo, waited for ever);
- the signature scenario uses 10 m pads (`pad_spacing_m: 10`, D-045), so all six take off and
  land without queueing;
- a critical battery outranks the generic failsafe on the cards and the banner:
  "Battery critical · failsafe" at the moment PX4 takes over (it said "Failsafe" first, and
  "Battery critical" only after the landing); one alert, not two.
**Why.** The brief's beat order: checklist all ready, then take-off. Before this the drones
took off while the checklist was still open and failing.
**Follow-ups (same day).** The wind rise moved from scenario t = 40 s to 55 s (sim ~88 s),
after three drones are on their lanes and before the battery (t = 70 s), so the screen shows the
brief's order: split, map grows, wind, battery. Ground station events and injected events are
in plain words ("Drone 3: PX4 is landing it (battery critical)", "battery set to 10 %"); the
agents' logs keep `state A -> B` for the tools. A dashboard opened or seeked mid-replay raises no
"Stale" / "No data" alert for a drone until it has had one fresh sample.
**Not changed.** Flight code, PX4 parameters, physics, the failure itself (`battery soc=0.1` at
70 s after all are airborne), the survey (200 × 210 m at 45 m, 5 m/s).
**Length.** About 40 s from launch to take-off, then 6.5–7 minutes to the debrief, against "about
3 minutes" in the brief. Most of it is the return and descent from the layered transit
heights (drone 6, official run 1: climbs 45 → 85 m to return, then descends at about 1.4 m/s, 60 s). Shortening it would need a smaller area, a lower
altitude or faster descent: a change to what is shown, so it is left for the owner to decide.

## D-047 Dashboard look rebuilt from zero (2026-12-25)
The owner asked for a new UI that matches a reference they sent (flat colour blocks, slanted edges,
heavy condensed headlines, black-and-white cutouts), with drone icons. Only the visual language is
taken; the name, pictures, icons and copy are ours. Data, keys, panels and checks stay.
- Dropped: the light theme (T). The look mixes light and dark blocks, so it has one version.
- GPS, attitude and health moved from every card to the selected drone's panel. A failure still
  shows on its card (status word, red edge) and in the banner.
- Colour blocks run to the screen edge; the 4 % projector safe area applies to text, in presenter
  mode only.
- Telemetry that arrives after a newer message is dropped (the signature recording has 103 such
  messages, up to about 2 s late; they made markers jump back).
- `dashboard/scripts/replay_bridge.mjs` stands in for ROS + foxglove_bridge when working on the UI.
  It does not replace a check against the real bridge.
