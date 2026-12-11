# Pinned versions

Status: **pinned 2026-12-09; confirmed on the target machine 2026-12-10 (Phase 1).** Any change
from here on is recorded here and in `DECISIONS.md` (D-001).

## Confirmed on the machine (2026-12-10)

| Component | Installed / measured | How checked |
|---|---|---|
| Ubuntu | 24.04.5 LTS, WSL2 kernel 6.18.58.1 | `/etc/os-release`, `verify_setup.sh` |
| PX4-Autopilot | v1.18.0, `make px4_sitl` built 1196/1196 targets | `git describe --exact-match`, build log |
| px4_msgs | v1.18.0 | `tools/build_ws.sh` tag check |
| Gazebo | gz-sim 8.15.0 (Harmonic) | `gz sim --versions` |
| ROS 2 | Jazzy, `ros_gz_bridge` (vendor packages) exchanges `/clock`, `Image`, `PointCloud2` with PX4's gz-harmonic | Phase 1 hover test + GPU gate |
| Micro XRCE-DDS Agent | v2.4.3 at `/usr/local/bin/MicroXRCEAgent` | bootstrap + hover test |
| Mesa | 25.2.8 (needs `GALLIUM_DRIVER=d3d12`, D-020) | `glxinfo -B`, Ogre log |
| NVIDIA | RTX 3070 8 GB, Windows driver 610.88 | `nvidia-smi` inside WSL |
| Node.js | v24.24.0 (nvm) | `node --version` |

### Added in Phases 6–8 (2026-12-11)

| Component | Version | Used for |
|---|---|---|
| Next.js / React | 16.5.1 / 19.3.1 | dashboard (`dashboard/package-lock.json` pins the rest) |
| Playwright (+ its Chromium) | 1.65.2 | `npm run verify`, `dashboard/scripts/demo_check.mjs` |
| Python: numpy / PyYAML / shapely | 1.26.4 / 6.0.1 / 2.0.3 (Ubuntu apt; run with `PYTHONNOUSERSITE=1`: a user-site numpy 2.x breaks shapely) | metrics, map quality, scenario generator, world builder |
| git-lfs | 3.4.1 | `bags/demo/` (the replay bag) |
| ROS 2 bag storage | mcap (rosbag2 Jazzy plugin) | run bags, replay |

Topic names in v1.18.0 carry the message version when it is not 0
(`uxrce_dds_client/utilities.hpp`): `/fmu/out/vehicle_status_v4`,
`/fmu/out/vehicle_local_position_v1`, `/fmu/out/vehicle_command_ack_v1`; `/fmu/in/*` used here are v0.
D-004's risk (two copies of the gz libraries) did not show: the Jazzy bridge talks to PX4's Gazebo.

| Component | Pinned | Why this one |
|---|---|---|
| Ubuntu (WSL2 distro) | **24.04 LTS (Noble)** | PX4's "current CI and release target"; ROS 2 Jazzy's Tier 1 platform |
| PX4-Autopilot | **v1.18.0** (tag `e148285b`) | Latest stable; no v1.18.x patch tag exists as of 2026-12-09 |
| px4_msgs | **tag `v1.18.0`** | v1.18 release notes: use the v1.18.0 tag of px4_msgs to match |
| Gazebo | **Harmonic (gz-sim 8, LTS)** | Installed by PX4 v1.18.0 `ubuntu.sh`; Gazebo's recommended pair for Jazzy |
| ROS 2 | **Jazzy Jalisco (LTS, EOL 2029-05-31)** | Official Gazebo pairing for Harmonic; runs on 24.04 |
| ros_gz | `ros-jazzy-ros-gz` (Jazzy vendor packages, Harmonic) | Official Jazzy ↔ Harmonic bridge |
| Micro XRCE-DDS Agent | **v2.4.3** (tag `73622810`) | The exact version PX4's ROS 2 guide tells you to build |
| Node.js | 24 LTS (via nvm, user space) | For Next.js dashboard; Ubuntu's apt Node is too old |

Tag hashes were read with `git ls-remote` on 2026-12-09. `setup/bootstrap.sh` checks out these
exact tags; it does not follow `main`.

## The one conflict in the official docs (read this)

No single page blesses this exact set, and no other set is blessed by all three projects either:

- **PX4's ROS 2 User Guide (v1.18)** still says: *"The supported and recommended ROS 2 platform
  for working with PX4 is ROS 2 'Humble' LTS on Ubuntu 22.04"*, and installs the bridge with
  `ros-humble-ros-gzharmonic`.
- **Gazebo's ROS installation page** marks Humble + Harmonic as **"⚡ Use with caution"**
  (non-official binaries). Its recommended pair for Harmonic is **Jazzy**.
- **PX4's Ubuntu dev-env page (v1.18)** says the *current CI and release target is Ubuntu 24.04*,
  and PX4's Gazebo page lists Harmonic as supported on 24.04.
- **Humble reaches end of life on 2027-05-31**, about five months from now, part-way through
  this project.

So the choice is between PX4's (stale-looking) ROS 2 wording and every other source. We take
**Ubuntu 24.04 + Jazzy + Harmonic + PX4 v1.18.0**: it is PX4's CI target, Gazebo's recommended
pair, and supported until 2029. The PX4 ↔ ROS 2 link (uXRCE-DDS + px4_msgs built from source) is
not tied to a ROS distro, which is why we judge the risk low. If Phase 1 shows a Jazzy-specific
problem, the fallback is 22.04 + Humble + Harmonic exactly as PX4's guide describes.
This is listed under "Review me" in `STATE.md`.

Not chosen: **ROS 2 Lyrical + Gazebo Jetty** runs on Ubuntu 26.04, which PX4 v1.18 says
*"is not yet supported"*. **Kilted** ends its life on 2026-12-31.

## Sources (read 2026-12-09)

- PX4 v1.18 release notes, px4_msgs tag guidance: https://docs.px4.io/v1.18/en/releases/1.18.html
- PX4 releases index (v1.18 = stable): https://docs.px4.io/main/en/releases/index.html
- PX4 Ubuntu dev environment (24.04 CI target, 26.04 not supported): https://docs.px4.io/v1.18/en/dev_setup/dev_env_linux_ubuntu
- PX4 Gazebo simulation (Harmonic/Ionic/Jetty on 24.04, env vars, lockstep): https://docs.px4.io/v1.17/en/sim_gazebo_gz/
- PX4 ROS 2 user guide (Humble wording, Agent v2.4.3, px4_msgs, QoS): https://docs.px4.io/v1.17/en/ros2/user_guide and https://docs.px4.io/v1.18/zh/ros2/user_guide
- PX4 v1.18.0 `Tools/setup/ubuntu.sh` (installs `gz-harmonic` on 22.04/24.04): https://github.com/PX4/PX4-Autopilot/blob/v1.18.0/Tools/setup/ubuntu.sh
- Gazebo ↔ ROS 2 pairing table: https://gazebosim.org/docs/all/ros_installation
- Gazebo vendor packages: https://gazebosim.org/docs/all/ros2_gz_vendor_pkgs/
- ROS 2 Jazzy apt install steps: https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html
- ROS 2 EOL dates: https://endoflife.date/ros-2
- WSL `.wslconfig` keys: https://learn.microsoft.com/en-us/windows/wsl/wsl-config
- CUDA/GPU on WSL (Windows driver only): https://docs.nvidia.com/cuda/wsl-user-guide/index.html

## Checked on the machine (Phase 1 list, all done: see the table at the top and STATE.md)

- `gz sim --versions` reports 8.x, and the Jazzy `ros_gz` bridge talks to PX4's gz-harmonic.
- PX4 v1.18 parameter names used in this repo (battery, failure injection, sensor noise) exist
  in `build/px4_sitl_default/parameters.xml`. We read that file instead of trusting memory.
- Whether v1.18 changed the default SITL simulator (its plan mentions "SIH as the default
  simulator"); we always build the explicit `gz_x500` target, so this should not matter.
