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
