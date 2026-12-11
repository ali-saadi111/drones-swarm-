# Interface (Phases 1-7)

What a drone looks like from ROS 2 and from the dashboard. Everything here is generated from
`config/swarm.yaml` + `config/sensors.yaml` by `tools/swarm_config.py`; `k` is the drone number
1..N. Checked against PX4 v1.18.0 source (`ROMFS/px4fmu_common/init.d-posix/rcS`,
`src/modules/uxrce_dds_client/dds_topics.yaml`, `msg/versioned/*.msg`).

## Identity per drone

| Item | Value | Where it comes from |
|---|---|---|
| Gazebo model | `drone_k` (PX4 `x500` + sensors by role) | `worlds/generated/models/drone_k/` |
| PX4 instance | `-i k-1` | `tools/swarm.sh` |
| MAV_SYS_ID | `k` | rcS: `px4_instance + 1` |
| UXRCE_DDS_KEY | `k` | rcS: `px4_instance + 1` (unique client key on the shared agent) |
| DDS namespace | `/drone_k` | env `PX4_UXRCE_DDS_NS=drone_k` (rcS passes `-n`) |
| uXRCE-DDS agent | one, UDP 8888, shared by all drones | `MicroXRCEAgent udp4 -p 8888` |
| VehicleCommand target | `target_system = k`, `target_component = 1` | |
| Clock | `/clock` from Gazebo; every node uses `use_sim_time:=true` | |

## Two sensor paths

**1. Flight-controller path (inside PX4).** Gazebo's IMU, magnetometer, barometer and NavSat
sensors on PX4's stock `x500_base` model → PX4 `gz_bridge` (gz-transport topics
`/world/<w>/model/drone_k/link/base_link/sensor/<name>/...`) → PX4 sensors / EKF2 → uORB →
uXRCE-DDS → ROS 2 under `/drone_k/fmu/out/`. Noise is set in PX4's model (unchanged).

| ROS 2 topic (PX4 v1.18.0 name) | Type | Rate |
|---|---|---|
| `/drone_k/fmu/out/sensor_combined` | `px4_msgs/SensorCombined` | ~250 Hz (IMU, averaged per integration) |
| `/drone_k/fmu/out/vehicle_status_v4` | `px4_msgs/VehicleStatus` | on change, ≤ 50 Hz |
| `/drone_k/fmu/out/vehicle_local_position_v1` | `px4_msgs/VehicleLocalPosition` | ≤ 50 Hz |
| `/drone_k/fmu/out/vehicle_global_position` | `px4_msgs/VehicleGlobalPosition` | ≤ 50 Hz |
| `/drone_k/fmu/out/vehicle_attitude` | `px4_msgs/VehicleAttitude` | ≤ 50 Hz |
| `/drone_k/fmu/out/vehicle_gps_position` | `px4_msgs/SensorGps` | ≤ 50 Hz |
| `/drone_k/fmu/out/battery_status_v1` | `px4_msgs/BatteryStatus` | 1 Hz |
| `/drone_k/fmu/out/vehicle_land_detected` | `px4_msgs/VehicleLandDetected` | on change |
| `/drone_k/fmu/in/offboard_control_mode`, `trajectory_setpoint`, `vehicle_command` | inputs | ≥ 2 Hz for offboard |

QoS for `/fmu/*`: best effort, transient local, keep last 1.

**2. Autonomy path (straight from Gazebo).** Camera and 3D LiDAR rendered by Gazebo's Sensors
system (ogre2, GPU) → `ros_gz_bridge` → ROS 2. PX4 never sees them.

| ROS 2 topic | Type | full mode | lite mode | Who has it |
|---|---|---|---|---|
| `/drone_k/camera/image` | `sensor_msgs/Image` rgb8 | 1280×720 @ 30 Hz | 640×360 @ 15 Hz | all |
| `/drone_k/lidar/points` | `sensor_msgs/PointCloud2` | 16 × 1024 @ 10 Hz | 16 × 512 @ 5 Hz | mappers |

Frames: `drone_k/camera_link`, `drone_k/lidar_link`. Noise: camera gaussian, pixel stddev
0.007 of full scale (see DECISIONS D-022 for how that is set); LiDAR gaussian 0.01 m on range.
Camera rates land at Gazebo's 4 ms physics step: 30 Hz is served as ~27.7 Hz.

## Dashboard feed (server side, through the WebSocket bridge)

| Topic | Type | Rate | Content |
|---|---|---|---|
| `/swarm/telemetry` | `std_msgs/String` (JSON) | 4 Hz | every drone: id, role, armed, mode, lat/lon, alt above take-off, speed, attitude, battery, GPS fix, age of its data |
| `/dash/drone_k/image` | `sensor_msgs/CompressedImage` | 2 Hz | JPEG, 320 px wide (320×180) |
| `/dash/drone_k/cloud` | `sensor_msgs/PointCloud2` | 2 Hz | xyz float32, ≤ 2048 points |

| `/gcs/map_preview` | `std_msgs/String` (JSON) | 0.5 Hz | merged map (≤ 6000 cells, grid coarsened to fit), footprints, coverage, per-drone agent state, `mission` {state standby/running/paused/aborted/done, type, name, altitude_m, separation_m}, `plan` {lanes [id,a,b], width_m, waypoints, owner {lane: drone}} |
| `/gcs/events` | `std_msgs/String` (JSON) | on change | `{t, ev, severity, k, …}`: agent state changes in plain words (`drone 3: PX4 is landing it (battery critical)`; machine-readable `st`, `prev`, `why` alongside), lane done (numbered from 1), lanes re-allocated, mission commands, mission done |
| `/swarm/sim_state` | `std_msgs/String` (JSON), latched + 1 Hz | | `{paused, world}` |
| `/replay/state` | `std_msgs/String` (JSON) | 4 Hz, replay only | `{pos, dur, playing, rate, sim_t, epoch, bag, marks}` |

From the dashboard (bridge `client_topic_whitelist`; nothing else can be published):

| Topic | Content |
|---|---|
| `/gcs/mission_cmd` | `{cmd: start, mission: {type: survey, altitude_m, area: {center, size, heading_deg}} or {type: formation, altitude_m, formation: {waypoints}}, drones: [k…]}` (start only while the ground station is in standby; merged over `autonomy/missions/<type>_langnau.yaml`); `{cmd: pause|resume|abort}`. The ground station relays to each `/drone_k/autonomy/command`. |
| `/swarm/sim_control` | `{pause: bool}` or `{cmd: toggle}` → Gazebo world control (DECISIONS D-037) |
| `/replay/control` | `{cmd: play|pause|toggle}`, `{cmd: seek, pos}`, `{cmd: rate, rate}` |

Agent commands (`/drone_k/autonomy/command`, `std_msgs/String` JSON): an agent started with a
mission that has `standby: true` waits on the ground until `start` (with the team and mission);
`pause` holds position from transit/survey/formation/return, `resume` continues, `abort` returns
home and lands (or stays on the ground if not yet airborne).

Only these topics are offered on the socket (bridge topic whitelist); raw sensor streams never
leave the machine. Bridge: see DECISIONS D-006.

## Worlds (Phase 3)
- `worlds/<name>.yaml`: anchor (lat, lon, `alt: dem`), `size_m`, data collections, launch site,
  survey points, `detail.full` / `detail.lite`. Building: `tools/fetch_world_data.py <name>` then
  `tools/build_world.py <name>`.
- `worlds/generated/<name>/<detail>/world.sdf` (+ `meshes/`), `world.json` (anchor, counts,
  simplifications, launch poses for 10 drones, survey points with local x/y/spawn/terrain z,
  `terrain_vs_dem`), `terrain_z.npy` (ground height grid).
- `worlds/generated/<name>/dashboard/basemap.{jpg,json}`: 1 px/m picture + its lon/lat corners
  and credits; served by the dashboard at `/world/basemap.json` and `/world/basemap.jpg` for the
  world in the current `swarm.json`.
- Local frame: ENU tangent plane at the anchor (Gazebo x = east, y = north, z = up, metres above
  the anchor's elevation). `tools/worldlib.py` `Frame` converts lat/lon/alt and LV95 ⇄ local.
- `swarm.json` gains `world`, `world_sdf`, `spawn`, `anchor`, `survey_points`.

## Environment, failures and radio (Phase 4)

| Name | Type | QoS | Rate | What |
|---|---|---|---|---|
| `/swarm/inject` (service) | `swarmsim_interfaces/srv/Inject` (target, action, args → ok, message) | services default | on call | the one control point: weather, failures, battery, comms; also from scenario YAML (`ros2 run swarmsim_env scenario FILE`) and the dashboard panel (S key) |
| `/swarm/events` | `std_msgs/String` JSON | reliable, keep last 50 | per call | every call and its answer, plus battery events |
| `/swarm/env_state` | `std_msgs/String` JSON | reliable, transient local (latched) | on change | wind, weather, per-drone gps/motor/comms/camera/lidar state |
| `/drone_k/perception/camera/image` | `sensor_msgs/Image` | sensor data | as camera | camera after the weather/drop stage (`sensor_fx`); **use this one for autonomy** |
| `/drone_k/perception/lidar/points` | `sensor_msgs/PointCloud2` | sensor data | as LiDAR | LiDAR after the weather/drop stage |
| `/drone_k/sim/battery` | `sensor_msgs/BatteryState` | reliable, depth 10 | 1 Hz | the pack model's voltage, current, state of charge (custom, DECISIONS D-030) |
| `/drone_k/radio/tx` | `swarmsim_interfaces/msg/RadioPacket` | reliable, keep last 500 | what you send | hand a packet to your radio (`dst` = `all` or `drone_j`) |
| `/drone_k/radio/rx` | `swarmsim_interfaces/msg/RadioPacket` | reliable, keep last 500 | what arrives | packets from other drones after loss, latency, jitter, range and bandwidth (DECISIONS D-031) |
| `/swarm/comms/stats` | `std_msgs/String` JSON | depth 10 | 1 Hz | relay counters per link |

Inject actions (target `world`, `all` or `drone_k`): `wind`, `calm`, `rain`, `fog`, `light`,
`clear`, `gps_loss`/`gps_restore`/`gps_stuck`/`gps_jump`/`gps_degrade`/`gps_noise`/`gps_clean`,
`baro_loss`/`baro_restore`, `mag_loss`/`mag_restore`, `imu_loss`/`imu_stuck`/`imu_restore`,
`motor_off` (`via=gz` stops the rotor in Gazebo, PX4 not told; `via=px4` PX4 failure injection),
`motor_restore`, `thrust`/`thrust_restore`, `camera_drop`/`camera_restore`,
`lidar_drop`/`lidar_restore`, `battery soc=`, `battery_drain x=`, `battery_reset`,
`battery_fail`, `comms`, `comms_down`/`comms_up`, `param name= value=`,
`px4_failure unit= type=`, `status`. What each does and whether it has an observable effect:
`docs/FAILURES.md`.

**Isolation rule.** A node in namespace `/drone_k` may subscribe only to `/drone_k/...`,
`/clock`, `/parameter_events`, `/rosout`. Other drones are reached only through
`radio/tx` → relay → `radio/rx`. The ground station (namespace `/gcs`) may read every drone's
downlink (`map/scan`, `map/photo`, `autonomy/status`, `tf`, `tf_static`) and nothing else of
theirs. `ros2 run swarmsim_env isolation_check` checks the live graph and greps `autonomy/` for
hard-coded drone topics; exit 1 on any violation.

## Frames and conversions

| Frame | Axes | Origin | Used by |
|---|---|---|---|
| PX4 local (`vehicle_local_position`) | NED: x north, y east, z down | that drone's EKF origin (`ref_lat`, `ref_lon`, `ref_alt`, set where it armed) — **differs per drone** | PX4 topics and setpoints |
| PX4 body | FRD: x forward, y right, z down | vehicle | `vehicle_attitude` q (FRD → NED, w x y z) |
| Mission ENU / TF `map` | ENU: x east, y north, z up | mission `reference` lat/lon/alt (= world anchor for the Langnau missions, so it equals Gazebo's world frame) | radio heartbeats, plans, maps, photos footprints |
| ROS body `drone_k/base_link` | FLU: x forward, y left, z up | vehicle | TF from the mapper |
| `drone_k/camera_link`, `drone_k/lidar_link` | FLU (camera: optical axis = +x) | mount pose from `config/sensors.yaml` `mounts` | sensors |

Conversions (all in `autonomy/swarmsim_autonomy/swarmsim_autonomy/geo.py`):
- position ENU ⇄ NED: `(e, n, u) = (y_ned, x_ned, -z_ned)`; mission ENU of a PX4 local point =
  ENU(EKF origin) + `(y, x, -z)`; ENU(EKF origin) from `ref_lat/ref_lon/ref_alt` with the exact
  WGS84 tangent plane (`Enu`).
- velocity: `(ve, vn, vu) = (vy, vx, -vz)`; a velocity setpoint sends `velocity = [vn, ve, ...]`.
- attitude: `q_ENU_FLU = q(NED→ENU) · q_NED_FRD · q(FLU→FRD)` with q(NED→ENU) = π about
  (1,1,0)/√2 and q(FLU→FRD) = π about x (`quat_ned_frd_to_enu_flu`, tested: level → level,
  PX4 yaw 90° (east) → ENU yaw 0°, PX4 pitch +10° → FLU pitch −10°).
- yaw: `yaw_enu = π/2 − yaw_ned` (PX4: from north, clockwise; ENU: from east, counter-clockwise).

## Reference autonomy (Phase 5): `autonomy/`

Two packages, built by `tools/build_ws.sh` (`colcon build --base-paths src ../autonomy`):
`swarmsim_autonomy` (on board: `agent`, `mapper`, `beacon`) and `swarmsim_gcs` (ground station).
Started by `tools/phase5_mission.sh` (inside `tools/swarm.sh --then`); `tools/phase5.sh` runs
the acceptance set. Missions: `autonomy/missions/*.yaml` (survey, formation).

Per drone k, namespace `/drone_k` (rates measured in the Phase 5 runs, docs/STATE.md):

| Topic | Dir | Type | QoS | Rate | Node |
|---|---|---|---|---|---|
| `fmu/out/vehicle_local_position_v1`, `vehicle_status_v4`, `vehicle_attitude`, `vehicle_land_detected`, `vehicle_global_position` | in | px4_msgs | best effort, transient local, depth 1 | PX4 | agent, mapper |
| `fmu/in/offboard_control_mode`, `fmu/in/trajectory_setpoint` | out | px4_msgs | same | 10 Hz | agent |
| `fmu/in/vehicle_command` | out | px4_msgs | same | on change (mode, arm, land) | agent |
| `sim/battery` | in | `sensor_msgs/BatteryState` | depth 10 | 1 Hz | agent |
| `radio/tx`, `radio/rx` | out / in | `RadioPacket`, JSON heartbeat ≈ 250 B | reliable, depth 500 | 2 Hz | agent |
| `autonomy/status` | out (downlink) | `std_msgs/String` JSON (heartbeat fields + `peers`, `leader`, `lanes_total`, `why`: reason of the last state change) | depth 10 | 2 Hz | agent |
| `perception/camera/image`, `perception/lidar/points` | in | Image, PointCloud2 | sensor data | 15 Hz, 5 Hz (lite) | mapper |
| `tf` (`map` → `drone_k/base_link`), `tf_static` (mounts) | out (downlink) | `tf2_msgs/TFMessage` | depth 50 / transient local | 20 Hz | mapper |
| `map/scan` | out (downlink) | `PointCloud2` in `drone_k/lidar_link`, voxel-thinned to the map resolution | depth 10 | 5 Hz while flying | mapper |
| `map/photo` | out (downlink) | `std_msgs/String` JSON (file, ENU position, ground footprint) | depth 10 | one per photo | mapper |

Heartbeat (radio, JSON): `k` id, `t` sim time, `p` ENU position (u = height above take-off),
`v` ENU velocity, `st` state, `done` finished lanes, `q` queued lanes, `cur` [lane, fraction],
`alloc` + `gen` (leader's re-allocation and its generation), `bat` state of charge.

Ground station, namespace `/gcs`:

| Topic | Type | Rate | What |
|---|---|---|---|
| `/gcs/tf`, `/gcs/tf_static`, `/gcs/cloud_in` | TF, PointCloud2 | as received | every drone's transforms and scans, merged for `octomap_server` |
| `/gcs/octomap_binary`, `/gcs/octomap_full`, `/gcs/octomap_point_cloud_centers`, … | `octomap_msgs`, PointCloud2 | on update | octomap_server's own outputs (frame `map`) |
| `/gcs/map_preview` | `std_msgs/String` JSON | 0.5 Hz | occupied cells thinned to 2 m (≤ 6000, highest per column kept), survey area, last 400 photo footprints, coverage, drone states; on the dashboard socket |
| `/gcs/coverage` | `std_msgs/String` JSON | 0.5 Hz | covered fraction, photos, per drone |

Outputs in the run folder: `images/drone_k/*.jpg` + one `.json` sidecar each (lat, lon, AMSL and
above-take-off height, attitude, camera mount, intrinsics fx fy cx cy, sim time, ground
footprint; position and attitude are PX4's estimate, not truth), `images/images_drone_k.csv`
(file, lat, lon, alt, roll, pitch, yaw, t: the layout photogrammetry tools import),
`map.bt` (OctoMap), `gcs_coverage.jsonl`, `gcs_coverage.png`, `gcs_final.json`.

**Coverage.** Survey rectangle rasterised on a 1 m grid; a cell is covered when it lies inside
the ground footprint of at least one photo (footprint = the image corners' rays from the
estimated pose intersected with flat ground at the take-off height). Coverage = covered cells /
cells in the rectangle. The acceptance compares the failure run against the run without failure.

### Swapping in your own autonomy
1. Make your package(s) under `autonomy/` (any ROS 2 build type); `tools/build_ws.sh` builds them.
2. Run one node set per drone in its namespace: `--ros-args -r __ns:=/drone_k -p use_sim_time:=true`.
   Use relative topic names (`fmu/in/...`, `radio/tx`); never `/drone_j/...` for another j.
3. Offboard control needs `offboard_control_mode` + a setpoint at ≥ 2 Hz before and during
   offboard; switch with `VEHICLE_CMD_DO_SET_MODE (1, 6)`, arm with
   `VEHICLE_CMD_COMPONENT_ARM_DISARM (1)`, `target_system = k`.
4. Talk to other drones only through `radio/tx` / `radio/rx`; expect loss and delay.
5. Replace `tools/phase5_mission.sh`'s agent/mapper lines with yours (or write your own `--then`
   script) and run `ros2 run swarmsim_env isolation_check` while it flies.
6. Start every process with `setup/env.sh` sourced: a full run has more than 32 ROS 2 processes,
   and without the wider Fast DDS discovery profile it loads (`config/fastdds_localhost.xml`,
   DECISIONS D-035) two late starters may never see each other.
7. The reference mapper takes its mounts as strings `camera_mount` / `lidar_mount` =
   `"x y z roll pitch yaw"` (m, degrees, relative to `base_link` FLU), filled from `swarm.json`.

## Run folder and scenario inputs (Phase 7)

`./launch.sh scenarios/<name>.yaml` (and `tools/batch.sh`, `./demo.sh`) leave everything about one
run in `logs/swarm/<time>-n<N>-<mode>/`:

| File | Written by | Content |
|---|---|---|
| `inputs/mission.yaml`, `scenario.yaml`, `variation.json`, `launch.json`, `run.json`, `git_rev` | `tools/scenario_gen.py` | the exact inputs (same seed + index = byte-identical, D-039) and the code version |
| `swarm.json` | `tools/swarm_config.py` | drones, roles, poses, topics, per-drone `variation` |
| `run.log`, `<process>.log` | every launcher | one log per process |
| `agent_k.log` | agent | `AGENT {json}` events: `state A -> B`, `plan`, `lane allocated to me`, `lane done`, `drone lost: lanes re-allocated` |
| `flight_drone_k.csv` | `flight_log` | 20 Hz: Gazebo truth (`tx ty tz`), PX4 estimate, attitude, GPS, nav state, failsafe flags, battery model (V, A, SoC), wind |
| `scenario_events.jsonl` | scenario node | every timed injection: `t_sim` (from airborne), `t_abs`, answer |
| `gcs_final.json`, `gcs_coverage.png`, `map.bt` | ground station | coverage, photo count, voxels; the OctoMap |
| `images/drone_k/*.jpg` + CSV | mapper | survey photos with position and attitude |
| `bag/` | `ros2 bag record` (`--record`, D-041) | every topic except raw images / clouds / map echoes |
| `load.jsonl`, `isolation.log` | `phase5_load.py`, `isolation_check` | real-time factor and CPU; the namespace isolation result |
| `metrics.json` | `tools/metrics.py` | the metrics and pass checks (formulas in its docstring and `tools/map_quality.py`) |

Beside it, `launch.sh` keeps the inputs it generated and its own output in
`logs/launch/<scenario>_<time>/` (`inputs/`, `generate.log`, `swarm.out`, `run` → the run folder);
with `--inputs DIR` (as `tools/batch.sh` does) those go to `DIR` and `DIR.launch/`, one per run.


## Mapping gate (D-043)
The mapper keeps scans and photos only while PX4 vouches for its position. Mission keys under
`mapping:`: `require_valid_position` (default true), `max_eph_m` (3.0), `max_epv_m` (5.0). Used
fields of `/drone_k/fmu/out/vehicle_local_position_v1` (v1.18 `VehicleLocalPosition.msg`):
`xy_valid`, `z_valid`, `dead_reckoning`, `eph`, `epv`; a message older than 0.5 s counts as
invalid. Own autonomy that publishes to `/drone_k/map/scan` should apply the same rule.
