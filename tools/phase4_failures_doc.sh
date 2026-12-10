#!/usr/bin/env bash
# Regenerate docs/FAILURES.md from the failure-matrix runs (logs/phase4/failures_*).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
{
cat <<'MD'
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

MD
echo "## Support matrix (measured; stock next to patched)"
echo
PYTHONNOUSERSITE=1 python3 tools/phase4_failures_report.py --stock logs/phase4/failures_stock_* --patched logs/phase4/failures_patched_*
cat <<'MD'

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
MD
} > docs/FAILURES.md
