# Scenarios

Two kinds of file live here.

## Scenario files (Phase 7): `./launch.sh scenarios/<name>.yaml`

A whole run: world, drones, start positions, mission, weather, scripted failures, radio, GNSS
model, random seed, pass rules. `tools/scenario_gen.py` turns one into the run's exact inputs
(DECISIONS D-039); `./launch.sh` flies it headless, records a bag and scores it
(`RUN_DIR/metrics.json`); `tools/batch.sh` runs several and writes a comparison report.

| file | what it shows |
|---|---|
| `signature.yaml` | the signature demo (`./demo.sh`): one lane per drone, wind picks up, drone 3's critical battery, PX4 lands it, the lane is re-allocated |
| `motor_failure.yaml` | full motor loss shown honestly: a rotor of drone 2 stops, it falls, the others take its lanes |
| `gps_radio.yaml` | gusty wind, 40 s GPS loss on drone 4, 40 s radio loss on drone 5 |
| `random_survey.yaml` | domain randomization: 10 runs, everything drawn from ranges |

```yaml
name: my_scenario                 # used in run names
seed: 7                           # every random draw comes from it (and from --index)
runs: 10                          # with randomize: indices 1..runs in a batch
repeat: 3                         # without randomize: the same inputs this many times in a batch
world: langnau                    # worlds/<world>.yaml (tools/build_world.py builds it)
drones: 6                         # 1..10
spawn: launch                     # launch (the world's launch field) or survey (its survey points)
mount: survey                     # payload mount set, config/sensors.yaml (survey = nadir camera)
mission: autonomy/missions/survey_langnau.yaml
mission_overrides:                # any mission key; area merges into the mission's area
  altitude_m: 45
  area: {size: [200, 210], center: [-150, 150], heading_deg: 0}
timeout_s: 1200                   # wall seconds; then the run counts as not finished
start: airborne                   # event times count from when every drone is airborne
comms: {latency_ms: 20, loss: 0.01}          # radio (comms_relay), also range_m, jitter_ms, bw_kbps
gnss: {hstd: 0.5, vstd: 0.9, tau: 60}        # PX4 SITL GNSS noise on every drone
wind:                             # each entry: from that time on
  - {at: 0, speed: 1.5, dir: 250, turb: none}               # dir = where it comes FROM
  - {at: 40, speed: 6, dir: 250, turb: light, gust_rate: 2, gust_amp: 3}
failures:                         # kinds: motor_off, battery_low, battery_critical, gps_loss, comms_down
  - {drone: 3, kind: battery_critical, at: 70}
  - {drone: 4, kind: gps_loss, at: 60, restore_at: 100}     # gps_loss / comms_down can come back
events:                           # optional: any other /swarm/inject call (docs/FAILURES.md)
  - "80s -> drone_2: imu_stuck"
pass: {coverage_min: 0.9, separation_min_m: 1.0}
randomize:                        # optional: ranges instead of fixed values (see random_survey.yaml)
  area: {size_m: [[180, 300], [180, 300]], heading_deg: [0, 90], center_jitter_m: 40}
  altitude_m: [45, 60]
  wind: {speed_ms: [0, 8], dir_deg: [0, 360], turb: [none, light, moderate], gust_prob: 0.5, ...}
  failures: {count: [0, 2], window_s: [35, 90], kinds: [...], restore_s: [20, 60]}
  vehicle: {payload_kg: [0, 0.4], camera_noise_x: [0.5, 2], lidar_noise_x: [0.5, 2], battery_capacity_x: [0.85, 1.05]}
  gnss_hstd_m: [0.3, 1.5]
  comms: {latency_ms: [10, 120], loss: [0, 0.08]}
```

`./launch.sh scenarios/random_survey.yaml --index 4` flies run 4 of the batch with exactly the
batch's inputs; `--seed S` changes the seed. `tools/scenario_gen.py FILE OUT --index I` shows the
inputs without flying.

## Event lists (Phase 4): `tools/swarm.sh --scenario <name>`

`demo_wind_gps.yaml`, `p5_failure.yaml`, `wind_on.yaml`, `wind_off.yaml`: only timed
`/swarm/inject` calls (`"60s -> drone_3: gps_loss"`) for a hover test or a mission started by
other means (`tools/phase5_mission.sh MISSION SCENARIO`). They have no `mission:` key.

`pad_spacing_m` (optional): distance between launch pads in metres; default the mission's
`separation_m` (8 m; D-045). Runs before 2026-12-11 used the world's 4 m grid.
