# From this simulator to real drones

What carries over to a real swarm unchanged, what has to be replaced, what the simulation results
do and do not show, and a staged path to the first real flights. Read with
`docs/SIM_VS_REALITY.md` (every approximation, numbered: "SVR #n" below), `docs/INTERFACE.md`
(topics) and `docs/DECISIONS.md` ("D-0nn").

PX4 parameter names below were checked against the pinned v1.18.0 build's `parameters.xml`;
names that only exist on real flight-controller builds are marked "(board)" and were not
checked here. Last check (2026-12-11): 53 upper-case names in this file, 50 found in v1.18.0
`parameters.xml`; the other three are `UXRCE_DDS_CFG` (board), `COM_RC_OVERRIDE` (named only to
say it is absent for multicopters) and `ROS_DOMAIN_ID` (an environment variable).

## 1. What the simulation results let you claim

| Claim | Supported? | Why |
|---|---|---|
| The autonomy runs on PX4's own ROS 2 interface, one namespace per drone, nothing shared but the radio | **yes** | isolation check on every run (Phases 4, 5, 7) |
| The swarm splits an area, re-allocates the lanes of a failed or low-battery drone and still covers it | **yes, in this model** | Phase 5 and the Phase 7 batch (section 6); coverage assumes flat ground and a perfect downlink (SVR #23, #24) |
| Drones keep 8 m apart | **only with this sim's GNSS** | the margin over the target was under 1 m (STATE.md); a real non-RTK GNSS error is 1–3 m (SVR #12), so the target needs margin or RTK (section 4) |
| A flight time / endurance figure | **no** | battery is a typical 4S model, not a measured pack (SVR #11) |
| Behaviour in rain, fog or at night | **no** | those change sensor data only (SVR #20) |
| Radio range | **no** | statistical link model, not propagation (SVR #21) |
| Obstacle detection near trees, wires, glass | **no** | the sim is unrealistically easy there (SVR #16, #17, #18) |
| Real-time behaviour of the autonomy | **partly** | lockstep hides compute delays; every run reports the real-time factor (SVR #2, #7) |

## 2. What carries over unchanged

- **The autonomy packages** (`autonomy/`): agent, mapper, beacon, ground station. They talk to
  PX4 only through PX4's uXRCE-DDS topics in their own namespace (`/drone_k/fmu/...`) and to
  each other only through `radio/tx` / `radio/rx` (INTERFACE.md, "Swapping in your own autonomy").
- **Mission files** (`autonomy/missions/*.yaml`): geographic reference, area, height, speed,
  separation, battery threshold. The ENU origin is a lat/lon/alt, not a simulator coordinate.
- **PX4 itself**: flight code is stock v1.18.0. The one patch (D-029) touches only the SITL gz
  bridge, which is not built for flight targets (SVR #22).
- **The dashboard and the metrics** as long as the same topics exist (`/swarm/telemetry` comes
  from `dashboard_feed`, which reads the same PX4 topics; `tools/metrics.py` reads the run folder).

## 3. What has to be replaced

| In the simulator | On a real drone | Work needed |
|---|---|---|
| PX4 SITL on the PC, `MAV_SYS_ID` = k | PX4 v1.18.0 on each flight controller, `MAV_SYS_ID` = k, `UXRCE_DDS_NS_IDX` / namespace `drone_k` | set per airframe; verify unique ids before arming |
| One uXRCE-DDS agent over UDP on localhost (D-024) | one agent per drone on its companion computer, client on a serial or Ethernet port (board serial config, e.g. `UXRCE_DDS_CFG` (board)); `UXRCE_DDS_DOM_ID` = the ROS domain | wire FC ↔ companion; measure topic rates (PX4 → companion link is never degraded in the sim, SVR #21) |
| `use_sim_time:=true` everywhere | wall clock (`use_sim_time:=false`), time synchronised (`UXRCE_DDS_SYNCT`, chrony/PTP on the companion) | timeouts in the agent (`lost_s`, offboard rate) are seconds of whichever clock runs |
| Gazebo camera and LiDAR (`perception/camera/image`, `perception/lidar/points`) | real drivers publishing the same topics, frames and mounts (`camera_mount`, `lidar_mount`) | calibrate intrinsics and mounts; real images have blur, rolling shutter, exposure (SVR #8, #24) |
| `comms_relay` statistical radio (D-031) | a real mesh / point-to-point radio carrying `radio/tx` / `radio/rx` | a bridge node per drone; measure loss, latency and range on site; keep the agent's heartbeat (≈ 250 B at 2 Hz) inside the link budget |
| Perfect downlink to `/gcs` (SVR #23) | limited telemetry link; photos stay on board | send only status and a coarse map preview live; collect images after landing |
| `battery_model` (D-030) | the real pack through PX4's battery estimation (`BAT1_N_CELLS`, `BAT1_CAPACITY`, `BAT_LOW_THR`, `BAT_CRIT_THR`, `COM_LOW_BAT_ACT`) | measure endurance with the payload; set the mission's `rtl_soc` from it, with reserve for wind |
| Stock / modelled GNSS (SVR #12) | a real receiver (1–3 m without RTK) | RTK, or raise `separation_m` / `avoid_m` (section 4) |
| `NAV_DLL_ACT=0`, no RC (D-016) | a ground link and RC; `NAV_DLL_ACT`, `NAV_RCL_ACT`, `COM_RCL_EXCEPT`, `COM_OF_LOSS_T` and `COM_OBL_RC_ACT` set to real actions (offboard loss → hold or return) | choose and test each failsafe on one drone first |
| `SYS_FAILURE_EN=1` (failure injection) | `SYS_FAILURE_EN=0` | never fly with injection enabled |
| Survey world and spawn field | the real site | geofence (`GF_ACTION`, `GF_MAX_HOR_DIST`, `GF_MAX_VER_DIST`), `RTL_RETURN_ALT` above the highest obstacle; check the mission area against current imagery |
| Space pauses the sim (D-037) | nothing can pause a real drone | map Space to "hold position" or disable it in the field build |

## 3a. Companion computer and wiring

Each drone carries its own companion computer running the same packages as one simulated drone
does here: `MicroXRCEAgent`, the agent, the mapper (if it maps), the beacon and the camera / LiDAR
drivers, all in namespace `/drone_k`. Ubuntu 24.04 + ROS 2 Jazzy is the tested stack (VERSIONS.md).

| | Raspberry Pi 5 (8 GB) | Jetson Orin Nano / NX |
|---|---|---|
| Fits | scouts (camera only), agent + beacon | mappers (LiDAR thinning + photos), future on-board perception |
| OS | Ubuntu 24.04 server, ROS 2 Jazzy from apt | JetPack's Ubuntu; check its Ubuntu release against Jazzy before buying (Jazzy targets 24.04; an older JetPack needs ROS 2 from source or a container) |
| Load measured here | 6 agents ≈ 1.6 desktop cores and 6 mappers ≈ 1.5 (Phase 7 `load.jsonl`), so about half a desktop core per drone in Python; a Pi 5 core is slower, so measure on the board (stage 3) | same; headroom for on-board perception |
| Power | 5 V 5 A from a separate BEC, not the flight controller's rail | 7–20 V input from the pack through its own regulator |

**Link to the flight controller (uXRCE-DDS).** PX4 starts its client from `UXRCE_DDS_CFG` (board
parameter; it selects the port, e.g. TELEM2 or Ethernet):

- *Serial* (any Pixhawk-class board): FC TELEM2 (TX, RX, GND; never connect the 5 V pins of both
  sides) to a 3.3 V UART on the companion (Pi 5: GPIO14/15, `/dev/ttyAMA0`, serial console
  disabled; Jetson: `/dev/ttyTHS1`) or a USB–UART adapter. Baud from the port's baud parameter
  (board), 921600 is usual. Companion: `MicroXRCEAgent serial --dev /dev/ttyAMA0 -b 921600`.
- *Ethernet* (Pixhawk 6X / 6C with Ethernet, or similar): `UXRCE_DDS_CFG` = Ethernet,
  `UXRCE_DDS_AG_IP` = the companion's address, `UXRCE_DDS_PRT` = 8888; companion:
  `MicroXRCEAgent udp4 -p 8888`. Lower latency and no baud limit; preferred for mappers.
- Both: `UXRCE_DDS_DOM_ID` = `ROS_DOMAIN_ID` (42 here), namespace `drone_k`
  (`UXRCE_DDS_NS_IDX` or the client's namespace setting), `UXRCE_DDS_SYNCT` = 1 so PX4 and the
  companion share a clock; run chrony on the companion.
- After wiring: `ros2 topic hz /drone_k/fmu/out/vehicle_odometry` must show the rate the agent
  expects (≥ 50 Hz here), and `ros2 topic list` must show only `/drone_k/...` for drone k.

## 3b. Sensor calibration

- **Flight controller** (QGroundControl, per airframe, after every hardware change): board
  orientation (`SENS_BOARD_ROT`), accelerometer, gyroscope, magnetometer (away from steel and
  power cables; `CAL_MAG0_ID` etc. record which sensor was calibrated), level horizon, radio,
  ESCs. GNSS antenna offset `SENS_GPS0_OFFX/Y/Z` and receiver delay `SENS_GPS0_DELAY`; IMU offset
  `EKF2_IMU_POS_X/Y/Z` if the board is not at the centre.
- **Battery**: `BAT1_N_CELLS`, `BAT1_CAPACITY`, `BAT1_V_CHARGED`, `BAT1_V_EMPTY`,
  `BAT1_R_INTERNAL`, and the power module's voltage / current scaling (board parameters); check
  the reported current against a clamp meter in hover.
- **Camera**: intrinsics (checkerboard, `camera_calibration`), then the mount (`camera_mount` in
  the mapper: x y z roll pitch yaw from the body frame) by photographing surveyed ground marks.
  Exposure: fixed shutter ≤ 1/1000 s against motion blur at 5 m/s (SVR #8).
- **LiDAR**: mount (`lidar_mount`) from the CAD and checked by scanning a flat wall from two
  headings; time sync of the driver (PTP or the driver's own sync) because the mapper stamps
  points with the message time.
- **Compass interference** with motors running (QGroundControl's compass-motor check).

## 3c. Parameters to re-tune

The sim flies PX4's stock x500 model; a real airframe needs its own values. All names checked
against v1.18.0:

| What | Parameters | How |
|---|---|---|
| Hover thrust | `MPC_THR_HOVER` | from a hover log; payload changes it |
| Attitude and rate gains | `MC_ROLL_P`, `MC_ROLLRATE_P` (and pitch/yaw) | PX4 autotune (`MC_AT_EN`) on one drone, copy to identical airframes |
| Position control | `MPC_XY_P`, `MPC_XY_VEL_MAX`, `MPC_XY_CRUISE`, `MPC_LAND_SPEED` | keep the mission's `speed_ms` (5) well below `MPC_XY_VEL_MAX` so wind leaves margin |
| Rotor geometry | `CA_ROTOR0_PX` … (control allocation) | from the frame's real dimensions |
| GNSS quality gates | `EKF2_REQ_EPH`, `COM_POS_FS_EPH`, `EKF2_GPS_CHECK` | defaults are reasonable; raise nothing to "make it arm" |
| Failsafe timing | `COM_FAIL_ACT_T`, `COM_DL_LOSS_T`, `COM_OF_LOSS_T`, `COM_RC_LOSS_T` | see section 3d |
| Mission (ours) | `separation_m`, `avoid_m`, `transit_step_m`, `lost_s`, `rtl_soc` | section 4 |

## 3d. Safety

- **Restore `NAV_DLL_ACT` (D-016).** The sim sets `NAV_DLL_ACT=0` because SITL has no ground
  link. On a real drone that would mean *no reaction to losing the ground link*. Set it to a
  real action (return or land) and `COM_DL_LOSS_T` to a tested value before the first flight.
  The same for `NAV_RCL_ACT` (RC loss), `COM_RCL_EXCEPT` (do **not** exempt Offboard from RC
  loss on real drones), `COM_OF_LOSS_T` + `COM_OBL_RC_ACT` (companion stops sending setpoints →
  hold or return), `COM_LOW_BAT_ACT` with `BAT_LOW_THR` / `BAT_CRIT_THR` / `BAT_EMERGEN_THR`.
- **RC override on every drone.** A pilot with a transmitter bound to each drone (or one
  transmitter per two drones with a clear hand-over plan). The flight-mode switch
  (`RC_MAP_FLTMODE`, `COM_FLTMODE1`…) takes the drone out of Offboard into Position or Return;
  the agent sees "PX4 left offboard" and stops commanding (this path ran in the Phase 7 batch).
  Moving the sticks alone does not take over a multicopter in Offboard in v1.18 (`COM_RC_OVERRIDE`
  is not built for multicopters), so pilots must be drilled on the mode switch.
- **Kill switch.** `RC_MAP_KILL_SW` on every transmitter, tested on the bench with props off.
  It stops the motors in flight: the drone falls; use only to prevent worse.
- **Geofence**: `GF_ACTION` (return), `GF_MAX_HOR_DIST`, `GF_MAX_VER_DIST`, `GF_SOURCE`; draw an
  inclusion polygon around the survey area plus margin. `RTL_RETURN_ALT` above the highest
  obstacle (trees here reach 30 m).
- **Failure injection off**: `SYS_FAILURE_EN=0`. Circuit breakers (`CBRK_*`) at their defaults.
- **Arming checks**: never use `COM_ARM_WO_GPS` or circuit breakers to make a drone arm.
- **Ground**: a launch area with spacing at least the sim's launch grid (4 m), people behind
  the launch line, a fire-safe LiPo bag, a written abort call ("all land", "all return").

## 3e. Replacing the radio emulation

In the sim every drone publishes `RadioPacket` on `/drone_k/radio/tx` and the `comms_relay` node
delivers it (after loss, latency, range, bandwidth) on the others' `/drone_j/radio/rx`. On real
drones `comms_relay` is not run; instead each companion runs a small **radio bridge** node:

- `radio/tx` → serialize (`src`, `dst`, `seq`, `stamp`, `payload`; ≈ 250 B heartbeat at 2 Hz) →
  the radio: UDP broadcast on a mesh network (802.11s Wi-Fi mesh, or a commercial mesh radio
  that presents an IP interface), or a serial packet radio. Packets for `dst = drone_j` can still
  be broadcast and filtered on receipt.
- radio → deserialize → `radio/rx`, dropping its own packets and duplicates (`seq`).
- Do **not** make the inter-drone traffic a ROS 2 DDS domain spanning all drones: that would
  give every drone every other drone's PX4 topics, which the isolation rule (INTERFACE.md) and
  the isolation check forbid, and DDS discovery over a lossy radio is fragile.
- Keep the stamps in the companion's clock (chrony-synchronised, or GNSS time) so `lost_s`
  works; measure loss / latency / range on site (stage 6) and put the numbers into the
  scenario's `comms:` block to re-run the same mission in the sim first.
- The ground station's downlink (`/gcs`) is a separate, lower-rate telemetry link; the sim's is
  perfect (SVR #23).

## 3f. Local flight regulations (for the operator to fill in)

This project cannot decide these. Fill in before any outdoor flight and keep with the flight log.

| Item | Answer |
|---|---|
| Country and authority (e.g. FOCA in Switzerland, which applies the EU drone rules) | |
| Category of the operation (open / specific / certified) and why | |
| Operator registration number; pilot competency certificates held | |
| Authorisation needed for several drones flown by one pilot / swarm? Reference | |
| Visual line of sight kept for every drone? Observers? | |
| Maximum height allowed at the site; height the mission flies (50 m here) | |
| Airspace at the site (controlled zones, aerodromes, temporary restrictions) checked on | |
| Distance to people, roads, railways (the Langnau site has both) | |
| Landowner permission | |
| Insurance (third-party liability) | |
| Privacy: photographs of private property, data handling | |
| Radio equipment legal in the country (frequencies, power) for the inter-drone radio | |
| Risk assessment (e.g. SORA in the specific category) done, reference | |

## 4. Numbers that must change before flying

- **Separation.** The agent yields when a pair is closer than `separation_m` (8 m), using the
  positions in the radio heartbeats, which are each drone's own estimate. In the sim the
  estimate is within centimetres (stock) or about 1 m (with `gps_noise`); the closest pairs
  measured by truth were 0.4–0.8 m above the 8 m target. With a non-RTK receiver two drones can
  each be 2–3 m off in opposite directions, so the yield distance should grow by at least the
  sum of both 95 % errors (≈ 2 × 3 m) unless RTK is used; the layered transit heights
  (`transit_step_m`) need the same margin vertically (vertical GNSS error is larger, SVR #12).
- **Lost-drone timeout** (`lost_s` 6 s). Tuned for the modelled radio (1 % loss, 20 ms). A real
  link with bursts of loss needs a measured value: too short and healthy drones are given up
  on (their lanes flown twice), too long and a failed drone's lanes wait.
- **Battery threshold** (`rtl_soc` 0.25) from measured endurance, not the model.
- **Wind limit.** Phase 4 measured hover error growing from 0.04 m to about 1 m RMS in moderate
  turbulence; the airframe's real wind limit comes from its maker and flight tests.

- **Landing spots.** The simulator's launch grid is 4 m (D-044: a drone that PX4 brings home
  after a failure lands next to one landing normally). With GNSS that has no RTK, space the real
  landing spots at least the mission separation apart (8 m+), and only land one drone at a time
  per area.

## 5. Staged path to real flights

Each stage repeats the previous stage's checks on the new hardware; `tools/metrics.py` gives the
same figures for any run folder that has the agent logs, a flight log and the ground station's
coverage file (a converter from PX4 ULog to the flight-log CSV does not exist yet).

1. **SITL batch** (done: Phase 7). Randomized missions with failures, unattended, scored.
2. **Bench, props off.** Each drone on the bench, propellers removed: power-up, companion boots,
   `ros2 topic list` shows only its namespace, arm/disarm, kill switch, every failsafe triggered
   by hand (unplug the companion → `COM_OF_LOSS_T` action; switch the transmitter off → RC loss;
   lower the bench supply → low battery), geofence with a fake position from QGroundControl.
3. **Hardware in the loop.** One real flight controller and companion computer, Gazebo still
   flying the airframe. Checks: topic rates and latency over the real FC ↔ companion link, time
   sync, the agent's behaviour on wall clock.
4. **One drone, tethered or in a cage.** Arm, offboard, hold, land through the agent; every
   failsafe (offboard loss, RC loss, low battery, geofence) triggered on purpose; RC override
   and kill switch in flight (tether short enough that a fall stays inside the cage).
5. **One drone, small survey** at the real site, low height, visual line of sight, pilot with RC
   override. Compare photo geotags, coverage and map (tools/map_quality.py needs a ground-truth
   model of the site; a survey-grade scan or the swisstopo data the sim world is built from).
6. **Two drones with the real radio.** Measure loss / latency over distance; set `lost_s`; test
   re-allocation by landing one drone by hand mid-mission.
7. **Full swarm**, then failure drills one at a time (land one drone, switch one radio off),
   each drill first run in the sim with the same scenario file and the measured radio numbers.

Do not move to the next stage until every check of the current one passed and its logs are kept.

Operations with several drones, beyond visual line of sight or over people need the national
aviation authority's authorisation (FOCA in Switzerland, which applies the EU drone rules);
plan for a risk assessment in the "specific" category. This document does not replace that.

## 6. What the Phase 7 batch showed

19 runs (10 randomized + 3 showcases × 3), all passed: 100 % coverage, no collisions, every
failed drone landed by PX4 and its lanes taken over (`docs/phase7_batch.md`). What that means for
real flights:

| Seen in simulation | Consequence for real flights |
|---|---|
| With 1–1.4 m GNSS noise the closest pair came to 3.8–4.7 m against an 8 m mission separation (up to 9 near-miss episodes per run) | The agents separate on *estimated* positions. Real GNSS (no RTK) is often worse than 1.4 m; before swarm flights raise `separation_m` to at least 15 m or fly RTK, and keep altitude layers per drone (section 5, stage 6) |
| Map quality falls with GNSS noise: Q 0.57–0.64 with none, 0.12–0.36 at ≥ 1 m (up to 39 % ghost cells), worse in gusts. Each drone places its scans with its own noisy estimate | Without RTK expect maps no better than the ≥ 1 m runs. Fly RTK, or add a scan-to-map alignment step before merging drones' maps. The mapper only keeps scans while PX4 vouches for its position (D-043); on real hardware also time-stamp scans at the sensor, not on arrival |
| A lost radio link was noticed by the others in 5–6 s; the silent drone itself carries on its lane (by design: it cannot know) | Real radios lose packets in bursts; keep `NAV_DLL_ACT` (section 3d) so PX4 itself returns a drone whose ground link is gone, and test link loss in stage 5 |
| Critical battery / motor failure: PX4 took over within 0.1–0.4 s and the swarm re-allocated in 0.4–0.8 s | PX4's own failsafes are what protect the aircraft; the autonomy only re-plans. Verify each failsafe on the bench (stage 2) before trusting it |
| Real-time factor 0.92–0.98 with 6 drones on this PC | Timing-sensitive code (separation, radio timeouts) was tested slightly slower than real time; re-check timeouts on the companion computer |

## 7. Gaps not closed by this project

Every approximation the simulator makes is listed, numbered, in
[SIM_VS_REALITY.md](SIM_VS_REALITY.md); each one is a way a real flight can differ from the
results here. The ones that matter most for moving to hardware:

- No ULog → flight-log converter, so real flights cannot yet be scored by `tools/metrics.py`.
- No detect-and-avoid: separation is by plan, height layers and yielding on reported positions.
- The PX4 ↔ companion link and the ground-station downlink are never degraded in the sim.
- Wind has no terrain or building shadow; rain, fog and night do not affect flight (SVR #20).
- Foliage, wires and glass are easier for sensors than in reality (SVR #16–#18).
- Results come from one PC at real-time factor about 0.9 with lockstep; compute that is too slow
  in real time can look fine here (SVR #2).
