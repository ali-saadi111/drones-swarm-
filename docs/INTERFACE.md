# Interface (draft, Phase 3)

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
