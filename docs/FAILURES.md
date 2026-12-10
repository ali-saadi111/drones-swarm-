# Failure support (Phase 4)

Every failure here was injected through `/swarm/inject` and judged by what changed in the sim
(sensor rates, PX4 estimator and failsafe flags, flight mode, Gazebo truth pose, PX4 console
errors), never by the command acknowledgement: PX4 acks every `MAV_CMD_INJECT_FAILURE` with
"accepted" whether or not anything happens. Tool: `ros2 run swarmsim_env failure_matrix <set>`
via `tools/phase4_failures.sh`; one drone hovering at 5 m, 6 s baseline, inject, observe, restore.

Columns: **Stock v1.18.0** = PX4 as released; **Patched (D-029)** = PX4 with
`patches/px4/*.patch` applied by `tools/build_px4.sh` (SITL gz bridge only, no flight code;
exact files in SIM_VS_REALITY #22).

Categories:
- **Built-in works**: stock PX4 + Gazebo produce the failure (battery off; SIM_GPS_USED;
  PX4 motor failure only with `CA_FAILURE_MODE` > 0).
- **Accepted but no effect (stock)**: GPS, baro, mag, gyro, accel failure injection. Under Gazebo
  the PX4 gz bridge ignores `failure_injection`; the ack is still "accepted".
- **Custom** (labelled; outside PX4's flight code):
  - SITL patch (D-029): GPS off/stuck/wrong, baro, mag, gyro, accel inside the gz bridge, plus a
    GNSS error model (`gps_noise`, `gps_degrade`).
  - Gazebo: motor stop (PX4's MotorFailure plugin, `via=gz`), reduced thrust per rotor
    (`thrust`, our SwarmEffects plugin), wind/turbulence (D-028).
  - ROS side: camera/LiDAR drop and weather (`sensor_fx`), battery pack model (D-030), radio (D-031).

## Support matrix (measured; stock next to patched)

| Case | Injected with | Stock v1.18.0 | Patched (D-029) |
|---|---|---|---|
| gps_off_px4 | `px4_failure unit=gps type=off` | no effect: GPS 30->30 Hz | **effect**: GPS 30->0 Hz; EKF cs_gnss_pos, cs_gps_hgt, cs_inertial_dead_reckoning; flags global_position_invalid, local_altitude_invalid, local_position_invalid; mode Descend/Offboard |
| gps_stuck_px4 | `px4_failure unit=gps type=stuck` | no effect: GPS 30->30 Hz | **effect**: GPS 30->30 Hz; fix frozen |
| gps_wrong_px4 | `px4_failure unit=gps type=wrong` | no effect: GPS 30->30 Hz | **effect**: GPS 30->30 Hz; jump 50 m; EKF cs_mag_3d |
| gps_few_sats_param | `param name=SIM_GPS_USED value=3` | **effect**: GPS 30->30 Hz; EKF cs_gnss_pos, cs_gps_hgt, cs_inertial_dead_reckoning; flags global_position_invalid, local_altitude_invalid, local_position_invalid; mode Descend/Offboard | **effect**: GPS 30->30 Hz; EKF cs_gnss_pos, cs_gps_hgt, cs_inertial_dead_reckoning; flags global_position_invalid, local_altitude_invalid, local_position_invalid; mode Descend/Offboard |
| baro_off_px4 | `px4_failure unit=baro type=off` | no effect: no rate, flag, mode, pose or PX4 error change | **effect**: PX4: "BARO #0 failed:  TIMEOUT!" |
| baro_stuck_px4 | `px4_failure unit=baro type=stuck` | no effect: no rate, flag, mode, pose or PX4 error change | **effect**: PX4: "BARO #0 failed:  STALE!" |
| mag_off_px4 | `px4_failure unit=mag type=off` | no effect: no rate, flag, mode, pose or PX4 error change | **effect**: EKF cs_mag_3d; PX4: "MAG #0 failed:  TIMEOUT!"; mode Offboard/Land |
| mag_stuck_px4 | `px4_failure unit=mag type=stuck` | no effect: no rate, flag, mode, pose or PX4 error change | **effect**: EKF cs_mag_hdg; PX4: "MAG #0 failed:  STALE!" |
| camera_drop | `camera_drop` | **effect**: camera 14->0 Hz | **effect**: camera 13->0 Hz |
| lidar_drop | `lidar_drop` | **effect**: LiDAR 5->0 Hz | **effect**: LiDAR 5->0 Hz |
| thrust_m1_60pct | `thrust motor=1 scale=0.6` | **effect**: tilt max 9 deg, height +0.1 m; EKF cs_mag_3d | **effect**: tilt max 9 deg, height +0.0 m; EKF cs_mag_3d |
| battery_model_low | `battery soc=0.2` | not judged here (battery model: see FAILURES.md "Battery") | not judged here (battery model: see FAILURES.md "Battery") |
| battery_off_px4 | `px4_failure unit=battery type=off` | **effect**: PX4 battery 100%->0%; mode Hold/Offboard/Land | **effect**: PX4 battery 100%->0%; mode Hold/Offboard/Land |
| motor1_off_gz | `motor_off motor=1 via=gz` | **effect**: tilt max 180 deg, height -4.9 m; EKF cs_mag_3d; flags fd_critical_failure | not run |
| motor1_off_px4 | `motor_off motor=1 via=px4` | no effect: tilt max 0 deg, height -0.1 m | not run |
| gyro_off_px4 | `px4_failure unit=gyro type=off` | no effect: IMU 250->250 Hz | **effect**: IMU 250->0 Hz; flags angular_velocity_invalid, attitude_invalid, global_position_invalid, local_altitude_invalid, local_position_invalid; PX4: "Accel #0 fail:  TIMEOUT!"; mode Termination/Offboard |
| accel_off_px4 | `px4_failure unit=accel type=off` | no effect: IMU 250->250 Hz | **effect**: IMU 250->0 Hz; flags attitude_invalid, global_position_invalid, local_altitude_invalid, local_position_invalid; PX4: "Accel #0 fail:  TIMEOUT!"; mode Termination/Offboard |
| motor1_off_px4_ca1 | `motor_off motor=1 via=px4` | **effect**: tilt max 177 deg, height -3.4 m; EKF cs_mag_3d; flags fd_critical_failure | not run |

"not run": that set ran on one build only. Motor cases need no patch (Gazebo plugin, or PX4's own
handling via `CA_FAILURE_MODE`), so they were measured on stock. gyro/accel off end in
**Termination** (PX4 cuts the motors: the drone falls), which is PX4's designed answer to losing
its only IMU; `failure_matrix` runs them last for that reason.
The "Land" in the patched mag_off row is the hover test ending during that case (the safe set
outran its 330 s hover; now 420 s), not a reaction to the magnetometer.

## Motor loss (measured as is, x500 at 5 m, motor 1)

| | Gazebo plugin (`via=gz`) | PX4, `CA_FAILURE_MODE=0` (default) | PX4, `CA_FAILURE_MODE=1` |
|---|---|---|---|
| Rotor stops | yes | **no** (failure ignored) | yes |
| PX4 motor-failure flag | never (no ESC telemetry in SITL) | never | never |
| PX4 reaction | `fd_critical_failure` only; mode stays Offboard, no disarm | none | `fd_critical_failure`; mode stays Offboard |
| Max tilt before touchdown | 178° (flips) | 0.4° | 173° (flips) |
| Touchdown after loss | 3.0 s | – | 0.95 s |
| Descent rate max / at touchdown | 11.1 / 3.8 m/s | – | 11.8 / 9.8 m/s |
| Attitude at touchdown | 107° tilt | – | 23° tilt |

A quadrotor cannot hold attitude on three rotors without a dedicated controller (PX4 has none for
multicopters), so a full motor loss is a crash from any height; the sim reproduces that. PX4 in
SITL never learns *which* motor failed: real ESC telemetry is what feeds `fd_motor_failure`.

## Battery

Pack model (D-030, custom): hover draws 16.8 A mean at 15.6–15.7 V from a 16.8 V resting 4S
pack (≈ 264 W for the 2 kg x500), state of charge falls ~10 % in 110 s (≈ 18 min to empty).
With 9 m/s wind and gusts the mean is the same within 1 % but peaks rise from 18.5 to 22.3 A.
`battery soc=0.2` sets the pack low: the model emits a "battery low" event on `/swarm/events`
and PX4 is told "battery empty" at the critical level, so its own failsafe lands the drone.
Linear time-based drain (PX4 SITL default) is not used when `--env` is on.
