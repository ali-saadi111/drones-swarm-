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

### D-006 Dashboard WebSocket bridge — open until Phase 2 measurements
- **Plan:** install both `foxglove_bridge` and `rosbridge_suite` (done in bootstrap) and measure
  binary point clouds, compressed images and throughput with 6 drones before choosing.
  Expected leaning: Foxglove bridge (binary CDR, no JSON/base64 for clouds), but this is not
  decided until measured. **[review]** once chosen.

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
To be filled in Phase 3 (terrain DEM, building footprints), once the world anchor is known.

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
