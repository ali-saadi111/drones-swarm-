# STATE

_Last updated: 2026-12-11 (all phases done; signature demo checked 3 times end to end)_

## Where we are
**Signature demo: done** (`./demo.sh`, 3/3 runs with all seven beats; see below).
**Phase 7 — Scenarios, metrics, batch runs: done.** A scenario is one YAML file (world, drones,
starts, weather, failures, mission, seed, optional randomization); `./launch.sh scenarios/<x>.yaml`
runs it headless, records a bag and scores it (`metrics.json`); `tools/batch.sh` runs many
unattended (resumable after a shutdown) and writes a comparison report. 19/19 runs passed:
10 randomized + 3 showcases × 3 (`docs/phase7_batch.md`). The Phase 7–8 brief arrived later by
relay (`docs/BRIEF_REMAINING.md`).

| Phase | Status |
|---|---|
| 0 Setup prep | done |
| 1 Environment | done: hover 3/3, GPU gate go |
| 2 Multi-drone, sensors, dashboard | done (one item under review: D-023 lite default) |
| 3 World | done (review: D-026 centre, D-027 builder) |
| 4 Weather, failures, comms | done (review: D-029 PX4 patch) |
| 5 Reference autonomy | done |
| 6 Full dashboard | **done** (Mapbox path not yet seen: no token) |
| 7 Scenarios, metrics, batch | **done** (findings: GNSS noise spoils the map; separation under noise) |
| 8 Sim to real | **done** (a plan; nothing here flies real hardware) |

## Signature demo acceptance (2026-12-11, `tools/demo_check.sh 3`, D-046)

Each run: `./demo.sh --no-browser` plus a headless browser on http://localhost:3000/?demo=1 at
1920 × 1080 that records when each beat appears on screen and screenshots it
(`dashboard/scripts/demo_check.mjs`), then the same beats from the logs. Three runs in a row,
nothing changed between them. Beat 6 is the time the banner appeared (recorded in the page);
beats 4 and 6 come within seconds of each other (sim 100–105 s). On screen the order is
1, 2, 3 (area and the six lanes together, sim ~60 s), 5 (wind, sim ~80 s), 4 (first drones on
their lanes, map growing, sim ~100 s), 6, 7: the wind rises while the drones are still in
transit at their layered heights. Folders: `logs/demo_check/<run>/` (`beat_N_*.png`, `beats.json`,
`result.json`).

| Run | Wall s at beats 1/2/3/4/5/6/7 | Banner after fault | Take-off → debrief | Max tilt | Coverage | Logs |
|---|---|---|---|---|---|---|
| 20261211-123700_run1 | 33 / 58 / 77 / 135 / 101 / 141 / 445 | -0.2 s | 6.5 min | 40° | 100 % | 7/7 |
| 20261211-124523_run2 | 33 / 60 / 81 / 140 / 106 / 140 / 444 | -0.2 s | 6.4 min | 42° | 100 % | 7/7 |
| 20261211-125345_run3 | 33 / 59 / 76 / 134 / 105 / 140 / 444 | -0.0 s | 6.4 min | 36° | 100 % | 7/7 |

Beats (screen / logs): 1 checklist "All 11 checks passed" with all six on the ground (standby),
then the start; 2 six climb together (arming → climb within 1 s); 3 the 200 × 210 m area from
`scenarios/signature.yaml`; 4 six lanes, map growing, first drones on their lanes; 5 wind 1.5 →
6 m/s, cards tilt up to 36–42°; 6 drone 3 "Battery critical" banner at the injection (sim 103.5 s),
card "Battery critical · failsafe", PX4 Land mode, five lanes after re-allocation; 7 debrief:
100 % coverage, 5 of 6 landed, closest pair 8.0–8.7 m, 115–116 photos, 2 critical events, 1 re-allocation.
Screenshots opened: beats 2, 4, 5, 6, 6b of run 1; 3 and 7 of run 2; 1 of run 3 (and every beat
of the trial runs).
Also checked: `./demo.sh --replay` (29.6 MB bag, Replay tag, 7:41 timeline, drone 3 down
mid-replay); `./demo.sh --gazebo` (window up, 1920 × 1032 3D view of Langnau,
`tools/gz_follow.sh 4` follows); `./demo.sh --draw` (`live_mission.mjs` 12/12: draw, start,
pause, resume, abort, Space). Ctrl-C / SIGTERM stop every process (tested 4 times).
**Not as briefed:** about 40 s to take-off and 6.4 min take-off → debrief, against "about 3
minutes" (D-046 says why and what shortening would cost).
Earlier attempts and the faults they found are in `logs/demo_check/superseded/`.
`npm run verify` after the dashboard changes, against the demo replay (`logs/verify_final.out`):
342/346. Every layout check passes (contrast, overflow, safe area, presenter text sizes, both
sizes, both themes). The 4 failures are feature checks written for the Phase 6 motor-failure
recording: at replay 300 s the signature drones have landed (no planned paths, nothing to
interpolate); drone 3 has a battery, not a motor, failure; the banner-timing check seeks to 6 s
before the first critical event and status alerts stay quiet for 5 s after a seek/play, so the
battery alert is swallowed there (live, the banner came with the card in all three runs). Not
re-run on the Phase 6 recording.

## Phase 8 acceptance (2026-12-11, `docs/SIM_TO_REAL.md`)

| # | Brief item | Where in SIM_TO_REAL.md | Result |
|---|---|---|---|
| 1 | Companion computer (Jetson / Raspberry Pi), wiring | §3a: comparison, TELEM2 serial / Ethernet wiring, power | done |
| 2 | uXRCE-DDS over serial or Ethernet | §3a: agent commands for both, `UXRCE_DDS_*` parameters | done |
| 3 | Parameters to re-tune, calibration | §3b calibration order; §3c table (hover thrust, rate/attitude gains, position limits, rotor geometry, sensor offsets, battery) | done |
| 4 | Replace the radio emulation with real radios | §3e: what `radio/tx`/`rx` maps to, measuring loss/latency, `lost_s` | done |
| 5 | Safety: geofence, RC override, failsafes, kill switch, NAV_DLL_ACT (D-016) restored | §3d, §2 table | done |
| 6 | Staged test plan: bench props off, tethered, one drone, swarm | §5, 7 stages (SITL, bench, HIL, tethered, one-drone survey, two drones, full swarm) | done |
| 7 | Regulations checklist for the owner | §3f fill-in table; §5 end (FOCA / EU "specific" category) | done (owner fills in) |
| 8 | Every gap, linked to SIM_VS_REALITY.md | §7 + "SVR #n" references (19) | done |
| 9 | Names checked against v1.18.0 | 53 names: 50 in `parameters.xml`; `UXRCE_DDS_CFG` (board), `COM_RC_OVERRIDE` (absent for MC, said so), `ROS_DOMAIN_ID` (env) | pass |
| 10 | Batch results carried over | §6 (separation under GNSS noise, map quality vs GNSS noise, link loss, failsafe timing); §4 landing spots (D-044/045) | done |

Not verifiable here: everything in SIM_TO_REAL.md is a plan for hardware this machine does not
have; MC stick override does not exist in v1.18 (`COM_RC_OVERRIDE` is fixed-wing/VTOL only), so
the RC takeover is by the flight-mode switch (§3d).

## Phase 7 acceptance (2026-12-11, `tools/phase7.sh`, 6 drones, lite)
Batch `logs/batch/phase7/` (report.md, batch.jsonl), copied to `docs/phase7_batch.md`. Inputs of
every run: `logs/swarm/<run>/inputs/`. Map quality formula: D-040, `tools/map_quality.py`.

| # | Criterion | Measured | Result |
|---|---|---|---|
| 1 | Same seed → identical inputs | `phase7.sh gen`: 5/5 regenerations byte-identical, other seed differs; batch: 3 showcases × 3 repeats, 5 input files each, 0 differ | pass |
| 2 | Metrics computed | every run: completion, coverage, map Q (C×A×(1−G) vs meshes), mission + flight time, energy, closest pair, near-misses, collisions, time to recover per failure | pass |
| 3 | 10 randomized runs unattended + report | random_survey i01–i10 (area, height, wind, failures, payload, sensor noise, battery, GNSS, radio latency/loss): 10/10 passed; 100 % coverage; Q 0.38 (0.20–0.56); 0 collisions | pass |
| 4 | Showcase ×3 with spread | signature Q 0.47–0.60, 383–398 s, closest 8.0–8.2 m, re-allocation 0.4–0.5 s; motor_failure Q 0.57–0.64, 436–438 s, 0.5–0.8 s; gps_radio Q 0.12–0.19, 494–498 s, 5.4–5.6 s | pass |
| 5 | Bags recorded | every run, ~370–470 MB each (raw images/clouds/map echoes excluded, D-041); git-ignored | pass |
| 6 | Shutdown mid-batch | PC went offline after run 8; `batch.sh` made resumable, resumed at run 9, partial run moved to `logs/stale/` | pass |

**Findings (real, not fixed quietly):**
- GNSS noise spoils the map. Map quality falls with the GNSS noise of the run: Q 0.57–0.64 with
  none (motor_failure), 0.42–0.60 at ~0.5 m, 0.12–0.36 at ≥1 m (ghosts up to 39 %, median height
  error 1.1–1.7 m); gusty wind makes it worse (random i08: no GPS loss, 1 m noise, gusts → Q 0.20).
  Each drone's map is placed by its own noisy estimate (h p95 2–3 m, v p95 3–4 m against truth),
  so overlapping lanes disagree. *Corrected 2026-12-11:* the first report blamed drone 4's GPS
  loss in gps_radio; its logs show the mapper had stopped at t=121 s (lane given up) before the
  estimate drifted (from 123 s, up to 290 m), so it inserted nothing while drifting. A position
  gate was added anyway (D-043, see below). Real fix for the map: RTK or a map-to-map alignment
  step (SIM_TO_REAL §6).
- Separation under GNSS noise: with 1–1.4 m GNSS noise the closest pair came to 3.8–4.7 m against
  the 8 m mission separation (near-miss episodes up to 9 per run); never below 1 m. The agents
  separate on estimated positions; real GNSS noise needs a larger margin or RTK (SIM_TO_REAL §6).
- Metrics fixes during the batch: airborne time no longer needs the `armed` column (empty in
  some flight logs); a drone's "reaction" counts only within 30 s of the failure. All 19 runs
  re-scored with the fixed `tools/metrics.py` (original lines in `batch.jsonl.orig`).

**Follow-up (same day): gps_radio re-run with the fixes** (`logs/batch/gate/`, `logs/batch/fixes/`;
Phase 7 runs kept as they were for comparison):

| batch | setup | run | Q | accuracy | ghosts | complete | closest m | near | time s | gated scans | pass |
|---|---|---|---|---|---|---|---|---|---|---|---|
| phase7 | 4 m pads, no fixes | r1 | 0.118 | 0.252 | 0.39 | 0.765 | 8.29 | 0 | 495.2 | 0 | True |
| phase7 | 4 m pads, no fixes | r2 | 0.189 | 0.33 | 0.27 | 0.785 | 6.3 | 4 | 497.8 | 0 | True |
| phase7 | 4 m pads, no fixes | r3 | 0.162 | 0.294 | 0.304 | 0.792 | 4.75 | 1 | 493.6 | 0 | True |
| gate | 4 m pads, map gate | r1 | 0.326 | 0.46 | 0.146 | 0.829 | 0.64 | 1 | 500.6 | 21 | False |
| gate | 4 m pads, map gate | r2 | 0.132 | 0.294 | 0.398 | 0.748 | 4.97 | 3 | 498.6 | 23 | True |
| fixes | 8 m pads, gate, landing wait | r1 | 0.259 | 0.378 | 0.159 | 0.815 | 10.77 | 0 | 445.8 | 23 | True |
| fixes | 8 m pads, gate, landing wait | r2 | 0.285 | 0.431 | 0.156 | 0.784 | 11.2 | 0 | 440.2 | 20 | True |
| fixes | 8 m pads, gate, landing wait | r3 | 0.338 | 0.506 | 0.189 | 0.824 | 9.32 | 0 | 442.6 | 22 | True |

- The 0.64 m pass (gate r1) was drone 4, brought home by PX4 after its GPS came back, landing
  next to drone 1 on the 4 m grid. Fixed by D-044 (wait for it) and D-045 (pads ≥ separation).
  With both: closest pair 9.3–11.2 m, no near-misses, in 3/3 runs.
- The map gate (D-043) dropped only 20–23 scans per run; it is not what moves Q. Q varies a lot
  between identical runs (gate r1 0.33 vs r2 0.13). The fixes batch scored 0.26–0.34 against
  0.12–0.19 before and finished ~50 s sooner, but three runs are too few to credit any one change;
  the cause of the low scores stays GNSS noise (finding above).

## Phase 6 acceptance (2026-12-11)
Live: `tools/phase6_demo.sh` (6 drones, lite) driven by `dashboard/scripts/live_mission.mjs`.
Recorded: `dashboard/scripts/verify.mjs` against a replay of a full survey with a motor failure
(`tools/replay.sh <bag>`), every view × 1920×1080 / 1280×720 × dark / light × normal / presenter.
Screenshots: `docs/screenshots/phase6/` (checked by eye).

| # | Criterion | Measured | Result |
|---|---|---|---|
| 1 | Live map: trails, cased paths, numbered markers, interpolation, partitions, wind | partitions 5, redrawn on re-allocation; marker moves between 4 Hz frames | pass |
| 2 | 3D view: swarm + growing map, dark bg, ground grid, size var, AA | 6 drones, 4–5 k points, antialias on, point size follows +/- | pass |
| 3 | Telemetry cards (battery, alt, speed, GPS, mode, attitude, health, failures) | all present; card + banner + timeline mark change together | pass |
| 4 | Camera: JPEG, aspect kept, ≤ 2x, overlay, "no signal" ≠ "stalled" | 320×180 contain, scale ≤ 2; both states shown | pass |
| 5 | Mission panel: draw, start, pause, resume, abort (live) | live_mission 12/12 | pass |
| 6 | Scenario panel live; event log + alerts with severity | injection live; replay says why it is off | pass |
| 7 | Presenter: P, cursor 3 s, no scrollbars, text ≥ 20 px, figures ≥ 48 px, 4 % safe area, banner ≥ 8 s | all automated, every view, both sizes and themes | pass |
| 8 | Pre-flight checklist from real checks | 11 lines; "Not checked yet" before each runs; failures shown | pass |
| 9 | Timeline, follow camera, keys 1-9/F/Space/M/P/T/+/-/? | ignored while typing; Space never presses a focused button | pass |
| 10 | Does pausing Gazebo trip PX4 failsafes or break lockstep? | 19 s pause mid-hover: no failsafe, no time gap, hover 3 cm → Space pauses the sim (D-037) | pass |
| 11 | Replay from a ROS 2 bag with scrubbing, same UI | `tools/replay.sh`; scrub seeks and re-sends state | pass |
| 12 | Debrief ≤ 6 figures; /calibrate + PROJECTOR_CHECK.md | 6 figures; 5-minute table | pass |
| 13 | Stale / loading / empty / error states on every panel | offline and stale tested | pass |
| 14 | Mapbox: token or labelled fallback; terms read before caching | fallback labelled; terms §1.9/§2.8.1 → no tile cache | pass |
| 15 | Build-failing checks: axe contrast, min text, overflow, safe area | `npm run verify`: 346/346 (every view, both sizes, themes, modes; data on screen checked first) | pass |
| 16 | Dashboard fps, 6-drone sim, 1920×1080 | 31–32 fps 2D and 3D in Chrome on the RTX 3070 (= that window's rAF cap) | pass |

Notes:
- The fps figure is from the Claude browser pane (Windows Chrome, GPU). Headless Chromium in WSL
  renders on the CPU (SwiftShader) and gets 2–10 fps while it shares the CPU with the sim; that is
  the test harness, not the dashboard. No sim fidelity was reduced.
- Map markers, trails and partitions are drawn on a canvas, so axe cannot check their contrast;
  drone colours were checked against both themes by hand and on /calibrate.
- The bag recorder sometimes ended without writing `metadata.yaml`; `sim_cleanup` now stops it
  first and rebuilds the index if needed (`ros2 bag reindex`).

## Phase 5 acceptance (2026-12-10, `tools/phase5.sh`, 6 drones, lite)

| # | Criterion | Measured | Result |
|---|---|---|---|
| 1 | Autonomy only via ROS 2; radio only between drones | isolation check passes in all 3 runs (agents, mappers, /gcs) | pass |
| 2 | OctoMap at a sustainable resolution | 0.5 m; octomap 0.7–0.85 core, ≤ 1.7 GB, sim RTF 0.9 (D-034) | pass |
| 3 | Geo-tagged images | JPEG + JSON sidecar + per-drone CSV (EKF lat/lon/alt, attitude) | pass |
| 4 | Live map, downsampled server-side | `/gcs/map_preview` 0.5 Hz, 2 m cells ≤ 6000 + footprints | pass |
| 5 | Formation, partition, lanes with overlap | V formation 5 waypoints; 8 lanes 40 m apart, photo every 14.1 m (75/60 %) | pass |
| 6 | Re-allocation on failure / low battery | lane 3 → drone 4; lanes 5, 6 → drone 6 | pass |
| 7 | Coverage with failure ≥ 90 % of without | 100 % / 100 % = 1.00 | pass |
| 8 | No collisions, min separation reported | 8.4 / 8.5 m (target 8), formation 4.8 m (target 4) | pass |
| 9 | docs/INTERFACE.md complete | Phase 5 topics, QoS, rates, frames, outputs, swap-in guide | pass |
| 10 | Demo: split, map grows, a drone fails, others cover | `tools/phase5_demo.sh` (screenshots below) | pass |

Demo screenshots: docs/screenshots/phase5_demo_split.jpg (lanes being flown, 150 s) and
phase5_demo_cover.jpg (330 s: drone 3 crashed, drone 5 home on low battery, drone 6 flying their
lanes, map 99 % covered). Seen there, for Phase 6: the map-info line overlaps the world label,
the height legend stops at 30 m, and a crashed drone still reads "armed" (PX4 never disarms it).
Details and load per run: docs/phase5_results.md. Coverage = share of 1 m cells of the survey
rectangle inside at least one photo footprint (flat ground at take-off height).

## Phase 4 acceptance (2026-12-10)

| # | Criterion | Measured | Result |
|---|---|---|---|
| 1 | Wind, gusts, Dryden turbulence | hover error RMS 0.04 → 0.94 m, tilt 0.2 → 13° (docs/phase4_wind.md) | pass |
| 2 | Rain/fog/light sensor-side only | `sensor_fx` stage; SIM_VS_REALITY #20 says no aero/electrical effect | pass |
| 3 | Failure matrix by observed effect | stock: 10 of 18 cases have no effect (all acked); patched: all sensor cases take effect | pass |
| 4 | Battery sag modelled | 4S pack model: 16.8 A hover, 16.8 → 15.6 V under load, ~18 min | pass |
| 5 | Realistic GPS noise | gps_noise: std 0.73 / 0.85 m (E/N), 2.3 m up; 50 % 0.96 m, 95 % 1.73 m | pass (see note) |
| 6 | Full motor loss, as is | flips, touchdown 1–3 s from 5 m, PX4 only `fd_critical_failure` | measured |
| 7 | Radio within 10 % of configured | loss, delay, jitter, range, bandwidth, link down: 9/9 (below) | pass |
| 8 | Isolation test | clean graph passes; a node reading drone_2 from drone_1 fails it | pass |
| 9 | One control service, panel + YAML | `/swarm/inject`; dashboard S panel; `scenarios/*.yaml` | pass |
| 10 | Demo: wind rises, drone 3 GPS lost | dashboard shows "GPS lost · failsafe", Descend (screenshot) | pass |

GNSS note: a 5-minute hover holds ~5 correlation times of the 60 s model, so the sample spread
is wide (simulated 5–95 %: std 0.49–1.19 m, lag-30 s autocorrelation −0.14…0.61; measured 0.2).
A fast component of ~0.3 m in the measured error (lag-1 s 0.86 vs 0.97 expected) is likely the
time offset between GPS fix and truth sample in the 20 Hz log; not resolved.

Radio (`tools/phase4_comms.sh`, 4 drones hovering, 20 Hz × 200 B per drone to all):

| Test | Measure | Configured (model) | Achieved | OK |
|---|---|---|---|---|
| base | loss | 0.109 (10 % + range term) | 0.107 | yes |
| base | delay = latency + transmit | 87.4 ms | 89.3 ms | yes |
| base | jitter | 15.0 ms | 14.9 ms | yes |
| range (r50 6 m) | loss at 4–9 m | 0.493 | 0.492 | yes |
| range | delay / jitter | 27.4 / 5.0 ms | 29.5 / 5.2 ms | yes |
| bandwidth 64 kbps | per sender (offered 128) | ≤ 64 | 60.8 | yes |
| link down (drone_2) | packets through drone_2 | 0 | 0 | yes |
| link down | loss on the other links | 0.010 | 0.013 | yes |

Delay runs ~2 ms over the model: the relay's 2 ms delivery timer plus two DDS hops.

## Phase 3 acceptance (2026-12-10)

| # | Criterion | Measured | Result |
|---|---|---|---|
| 1 | Mixed world from config | `worlds/langnau.yaml` → full + lite SDF, loads in ~1 s | pass |
| 1 | RTF, lite world + lite sensors | 1 drone 1.00, 6 drones 0.95 | pass |
| 1 | (info) full world + full sensors | 1 drone 1.00, 6 drones 0.57 (as D-023) | info |
| 1 | 6-drone hover on Langnau, GUI on | 6/6, max alt err 0.146 m | pass |
| 2 | PX4 GPS vs gz truth, 3 points | ≤ 0.015 m h, ≤ 0.041 m v (limit 2 m) | pass |
| 3 | gz terrain vs DEM, 3 points | ≤ 0.031 m full, ≤ 0.091 m lite | pass |
| 4 | Gazebo shots: town edge, country | 6 shots (full + lite), checked | pass |
| 4 | Dashboard 1920×1080 both themes | fallback map on our data; axe 0 fails | pass |
| 5 | Docs, demo checkpoint, commit | D-026, D-027, licences, SVR #12, #14–#19 | pass |

### GPS vs Gazebo truth (full world; logs/phase3/…/survey_full.json)
Truth = drone pose from Gazebo (+ the GPS antenna offset), turned into lat/lon by gz-math
(cross-checked with our own WGS84 conversion: identical). PX4 = `vehicle_global_position`,
mean over 10 s at rest; max = worst single sample. Limit 2 m.

| Point | gz truth lat / lon / alt | PX4 lat / lon / alt | h err | v err | pass |
|---|---|---|---|---|---|
| junction | 46.9392554 / 7.7874771 / 675.832 | 46.9392554 / 7.7874771 / 675.839 | 0.006 | +0.007 | yes |
| bldg corner | 46.9359366 / 7.7855556 / 670.302 | 46.9359366 / 7.7855558 / 670.261 | 0.010 | -0.041 | yes |
| hilltop | 46.9315093 / 7.7788290 / 828.934 | 46.9315093 / 7.7788290 / 828.941 | 0.005 | +0.007 | yes |

Max single-sample error: 0.038 m horizontal, 0.049 m vertical. Lite world: ≤ 0.015 / 0.022 m.

### Terrain height vs the DEM (swissALTI3D 2 m)
Gazebo ground under the drone (= drone height − its measured 0.013 m rest offset) against the DEM
at the drone's true position. **Tolerance 0.3 m (full) / 0.5 m (lite):** the mesh is a linear
interpolation between DEM posts 3 m / 6 m apart, and 95 % of all 2 m posts in the square lie
within 0.26 m / 0.50 m of it (world.json `terrain_vs_dem`); the DEM itself is good to ~0.3–0.5 m.

| Point | DEM (m) | full gz − DEM | lite gz − DEM | pass |
|---|---|---|---|---|
| junction | 675.64 | −0.017 | +0.005 | yes |
| bldg corner | 672.21 (spawn 3–8 m off) | +0.025 | +0.017 | yes |
| hilltop | 828.45 | −0.031 | −0.091 | yes |

Whole square, mesh vs every DEM post: full RMS 0.13 m, p95 0.26, max 3.2 m (cliffs, river
banks); lite RMS 0.23, p95 0.50, max 4.4 m.

### Benchmark on Langnau (logs/bench/, headless, drones at rest, all sensors read)

| Drones | Mode | RTF | CPU % | RAM GB | GPU % | VRAM GB | Cam / LiDAR rate (wall) |
|---|---|---|---|---|---|---|---|
| 1 | lite | 1.00 | 1.6 | 2.5 | 12 | 2.2 | 0.99 / 1.00 |
| 6 | lite | 0.95 | 15.4 | 3.1 | 35 | 2.3 | 0.83 / 0.96 |
| 1 | full | 1.00 | 3.2 | 3.3 | 37 | 2.4 | 0.95 / 0.99 |
| 6 | full | 0.57 | 17.3 | 4.3 | 42 | 2.7 | 0.37 / 0.39 |

## Phase 2 acceptance (kept) (2026-12-10)

| # | Criterion | Measured | Result |
|---|---|---|---|
| 1 | N from one value (swarm.yaml `drones`) | 1, 4, 6; own PX4 `-i k-1`, `/drone_k` | pass |
| 1 | Unique MAV_SYS_ID / UXRCE_DDS_KEY | both = k (PX4 rcS: instance + 1) | pass |
| 1 | Take off together, hover 30 s, land | N=1: 1/1, N=4: 4/4, N=6: 6/6 (GUI on) | pass |
| 1 | Hover quality (all 11 drones) | RMS 0.031–0.038 m, max alt err ≤ 0.15 m | pass |
| 1 | Lite / full modes, mappers / scouts | `sensor_mode`, `mappers` in swarm.yaml | pass |
| 2 | Sensor rates ±20 %, 6 drones lite (wall) | cam ≥ 0.85, LiDAR 0.92, IMU 0.92 | pass |
| 2 | Same, full mode | 1 drone pass; 4 and 6 drones fail (D-023) | partial |
| 2 | Noise measured vs configured | see table below | pass |
| 3 | Bridge chosen with 6 drones (D-006) | foxglove_bridge; no drops under stress | pass |
| 4 | Dashboard: map, cards, themes, scale | live with 6 drones; fallback map | pass |
| 5 | Contrast (axe), 4 shots | 0 fails at 4.5:1 and at 7:1 | pass |
| 5 | No scroll, weight ≥ 400, 4 % safe area | yes / 400 / 4.0 % each side | pass |
| 6 | Benchmark table incl. dashboard fps | below | pass |
| 7 | Docs, demo checkpoint, commit | this file, INTERFACE, D-006, D-021–D-025 | pass |

### Sensors: 6 drones, lite, at rest (logs/bench/…/measure_6_lite.json)

| Sensor (path) | Rate wall / sim (target) | Noise measured | Configured |
|---|---|---|---|
| Camera 640×360 (gz → ROS) | 12.8–13.4 / 13.9–14.6 Hz (15) | 0.0061–0.0062 | 0.007 |
| LiDAR 16×512 (gz → ROS) | 4.61 / 5.0 Hz (5) | 0.0098 m | 0.01 m |
| IMU, Gazebo raw (drone 1) | 230.7 Hz (250) | acc 0.0064, gyro 0.00088 | 0.0064, 0.00087 |
| IMU via PX4 sensor_combined | 230.5–230.7 Hz (250) | acc 0.0045, gyro 0.00062 | 0.70× (avg.) |

Rates are below target by the RTF (0.92); in sim time the LiDAR is exact and cameras land on the
4 ms step grid. Camera noise reads 12 % low (heavy-tailed shader noise, clipping; D-022).

### Benchmark: headless, drones at rest, every sensor bridged and read (logs/bench/)

| Drones | Mode | RTF | CPU % | RAM GB | GPU % | VRAM GB | Cam wall/sim | LiDAR wall/sim |
|---|---|---|---|---|---|---|---|---|
| 1 | lite | 1.00 | 17.2* | 2.1 | 14 | 2.3 | 0.96 / 0.96 | 1.00 / 1.00 |
| 4 | lite | 1.00 | 14.7 | 2.7 | 23 | 2.7 | 0.89 / 0.90 | 1.00 / 1.00 |
| 6 | lite | 0.92 | 19.4 | 3.0 | 37 | 2.4 | 0.85 / 0.93 | 0.92 / 1.00 |
| 1 | full | 1.00 | 3.7 | 2.4 | 31 | 2.2 | 0.90 / 0.90 | 0.98 / 0.98 |
| 4 | full | 0.94 | 21.7 | 2.6 | 41 | 2.5 | 0.65 / 0.70 | 0.86 / 0.92 |
| 6 | full | 0.63 | 19.8 | 2.9 | 41 | 2.5 | 0.43 / 0.69 | 0.55 / 0.87 |

Cam/LiDAR: slowest drone's rate as a fraction of target. CPU % of all 22 WSL processors.
*1-drone lite CPU is an outlier (other cells ≤ 4 % per drone); not re-run.

**Dashboard fps** (6 drones lite *flying*, feed + bridge + Next.js + headless Chromium 159 in
WSL at 1920×1080): **60 fps** mean, frame p50 16.7 ms, p95 16.7 ms, max 16.8 ms (vsync cap).
Sim during that run: RTF 0.90, CPU 40 %, RAM 4.4 GB, GPU 36 %, VRAM 2.3 GB. **The projector's
browser runs on Windows and will differ**; checked from Windows only that the page (HTTP 200)
and the bridge port answer.

## What works
- Phase 6: `tools/phase6_demo.sh` (6 drones, standby survey: draw the area, press Start),
  `tools/replay.sh BAG [--rate X] [--paused]` (any run recorded with `DASH_RECORD=1`),
  dashboard `/calibrate`, `npm run lint`, `npm run verify` (build-failing layout/contrast checks
  and feature tests against a replay), `dashboard/scripts/live_mission.mjs` (live end to end);
  docs `docs/DASHBOARD.md`, `docs/PROJECTOR_CHECK.md`.
- World pipeline: `tools/fetch_world_data.py`, `tools/frame_world.py`, `tools/build_world.py`
  (`worlds/<name>.yaml` → `worlds/generated/<name>/{full,lite}/`), `tools/phase3_survey.sh`
  (GPS + terrain check), `tools/gz_shots.sh` (Gazebo GUI pictures from set viewpoints).
- `tools/swarm.sh --world NAME --spawn launch|survey`; default world in swarm.yaml (`langnau`);
  `--world default` still gives PX4's flat grey world.
- Dashboard fallback map draws the world's own aerial photo + building outlines, with data credits.
- `tools/hover_demo.sh` (Phase 2 demo, below); `tools/swarm.sh` (any N, mode, `--test hover`,
  `--dashboard`, `--with/--then CMD`); cleans up everything on exit or Ctrl-C.
- `tools/swarm_config.py`: swarm.yaml + sensors.yaml → per-drone models, bridge list, swarm.json.
- `tools/measure.sh`, `tools/bench.sh`, `tools/bridge_compare.sh`, `tools/dash_capture.sh`.
- ROS 2: `hover_test` (now `ns`, `sys_id`), `sensor_check`, `dashboard_feed`, `sensor_rates`.
- `dashboard/`: Next.js 16 + TypeScript, production build, Inter self-hosted (@fontsource),
  dark/light (T), scale (+/−, saved), fallback map, `npm run shots|fps|bridge-compare`.
- Phase 1 tools unchanged (`phase1_hover.sh`, `phase1_gpu_gate.sh`).
- Phase 5: `tools/phase5.sh base fail formation report` (runs + docs/phase5_results.md),
  `tools/phase5_demo.sh` (SHOTS=1 for screenshots), `tools/swarm.sh --mount survey`; missions in
  `autonomy/missions/`, packages `swarmsim_autonomy` (agent, mapper) and `swarmsim_gcs`.
- Phase 4: `tools/swarm.sh --env` (env_manager, sensor_fx, battery_model, comms_relay, beacons),
  `--scenario FILE`, `--log` (flight_log CSVs), `ros2 run swarmsim_env inject <target> <action>`,
  `failure_matrix`, `isolation_check`; `tools/build_px4.sh` (applies `patches/px4/`, rebuilds);
  checks `tools/phase4_{failures,wind,comms,gnss,isolation}.sh`, `tools/phase4_all.sh`,
  `tools/phase4_failures_doc.sh` (regenerates docs/FAILURES.md).

## What is broken / unverified
- **Full sensor mode with 4–6 drones misses real time on this PC** (D-023; review it).
- **Mapbox path unverified:** `dashboard/.env.local` does not exist, so only the fallback map
  (our own photo + buildings) has been seen. The Mapbox code (now centred on the anchor) has
  never run.
- One capture run (6 drones + GUI + screenshots + headless browser at once) failed the hover:
  RTF fell, PX4 logged IMU timestamp errors and its battery failsafe started an RTL. The same
  hover without the capture load passed 6/6 three times. Heavy recording during a flight can
  starve the sim on this PC.
- Trees, wires and the rail masts are modelled (positions partly invented: SIM_VS_REALITY
  #17, #18); no sensor has been pointed at them yet (Phase 5).
- swissALTI3D's own required source wording not found (English pages); we credit "© swisstopo".
- Dashboard fps measured in Windows Chrome (GPU) at 1920×1080: 31–32 fps, which is that
  window's own refresh cap; not yet on the projector PC itself.
- Space pauses the whole simulation; with several dashboards open, any of them can pause it.
- The shot checker flags one element per card as overflowing by < 1 px at 1920×1080; nothing is
  visibly cut off in the screenshots.
- Map markers are drawn on canvas, so axe does not check them; their colours have dark + white
  outlines by design, not by measurement.
- Battery and GNSS realism now exist but only with `--env` (pack model) and `gps_noise` (patched
  build); default runs keep PX4's stock behaviour.
- Rain/fog/light change sensor data only; wind is the only weather that moves the drone.
- What PX4 does when the companion (autonomy) process dies mid-flight is not measured (D-016).
- Phase 5 was run only on lite settings; full sensor mode with mapping was not tried (D-023).
- Coverage assumes flat ground; the downlink to the ground station is perfect (SIM_VS_REALITY #23, #24).
- Separation is kept by take-off order, height layers and yielding, not by a certified detect-and-avoid;
  the margin over the target was 0.4–0.8 m.
- Processes started without `setup/env.sh` miss the wider DDS discovery profile (D-035).

## Resume
```bash
cd ~/dev/swarmsim && ./setup/verify_setup.sh && tools/build_ws.sh && tools/fetch_world_data.py langnau && tools/build_world.py langnau && tools/swarm.sh --drones 4 --headless --test hover
```
Then, in Claude Code: `Continue from docs/STATE.md`.

## Phase 3 demo checkpoint
**One command** (inside Ubuntu-24.04, from `~/dev/swarmsim`), then open
**http://localhost:3000** on Windows (F11 for full screen):
```bash
tools/hover_demo.sh
```
**What appears:** the Gazebo window opens on the Langnau world: green hills, forest, a valley
town with red roofs (lite mode shows the buildings as plain boxes). Six quadcopters stand in an
open field at the edge of town. The dashboard map is our own aerial photo with building
outlines, marked "Fallback map", credits at the bottom. All six take off, hold 5 m for 60 s,
land. Ctrl-C stops everything. Pictures: `docs/screenshots/phase3/`.

**Read aloud — what you're looking at:** "This is a real place: the edge of Langnau in the
Emmental, built automatically from Swiss federal survey data: the ground to within a few
centimetres, every building from the national 3D model, roads, forest, power lines and street
lamps from OpenStreetMap. The simulator and the drones' GPS share one geographic anchor, so a
drone's GPS position here is the real coordinate of that field. We checked it at a road junction,
a building corner and a hilltop: the GPS agrees with the simulator's truth to within five
centimetres."

## Phase 2 demo checkpoint (kept)
**One command** (inside Ubuntu-24.04, from `~/dev/swarmsim`), then open
**http://localhost:3000** in a browser on Windows (F11 for full screen):
```bash
tools/hover_demo.sh
```
**What appears:** after ~30 s the Gazebo window shows six quadcopters on a grey plane in a 2 × 3
grid. The dashboard shows a map with six numbered coloured markers and six cards. All six take
off together, climb to 5 m (cards: altitude ~5.0 m, mode "Offboard · armed", status ✓ OK), hold
for 60 s, land and disarm. Everything stays up until Ctrl-C, which stops every process. Press T
for the light theme, + / − to resize. The map says "Fallback map" until a Mapbox token is added.

**Read aloud — what you're looking at:** "Six drones, each running its own copy of the real PX4
flight software, in one simulated world. Each one has a camera, the first ones also a 3D laser
scanner, with realistic sensor noise. A ROS 2 program flies all six at once over the same link a
companion computer would use. This dashboard is what the operator sees: each drone's position,
height, battery, mode and attitude, refreshed four times a second, colours chosen to stay
readable for colour-blind viewers and on a projector. If a drone stops reporting, its card fades."

## Phase 1 demo checkpoint
**One command** (inside Ubuntu-24.04, from `~/dev/swarmsim`):
```bash
tools/phase1_hover.sh
```
**What appears:** after ~15 s a Gazebo window opens on a grey ground plane with the x500
quadcopter in the middle, camera following it. It spins up, climbs straight to 5 m in ~7 s,
holds still for 30 s, descends and lands; the window closes on its own and the terminal prints
`PHASE1_HOVER passes=1/1`.

**Read aloud — what you're looking at:** "This is the real PX4 flight firmware, the same code
that runs on the drone, flying a simulated quadcopter in Gazebo. Nothing here is scripted inside
the simulator: a separate ROS 2 program sends it 'arm, go to 5 metres, hold, land' over the same
DDS link a companion computer would use. It holds position to within about four centimetres, then
lands and switches its motors off, and every process is shut down cleanly so the next run starts
fresh."

## Section 0 (defaults, see DECISIONS.md)
- CPU / RAM: measured: i7-13700F 24 threads, 32 GB → WSL 24 GB / 22 processors (D-011)
- World anchor: Langnau im Emmental edge, ≈46.939 N 7.787 E, 1.5 × 1.5 km (D-012)
- Claude Code: Remote Control on Windows calling `wsl.exe` (D-013)
- Projector: 1920×1080 16:9, dim room, dark theme default (D-014)
- Screens: mirrored (D-015)
- Mapbox token: you place it in `dashboard/.env.local` as `NEXT_PUBLIC_MAPBOX_TOKEN` (never committed, never printed)

## Machine (measured)
i7-13700F (24 threads), 32 GB RAM, RTX 3070 8 GB (driver 610.88), WSL 3.0.5 / WSLg 1.0.79.
WSL gets 24 GB / 22 processors / 16 GB swap (`.wslconfig`; the old file is `.wslconfig.bak-2026-12-09`).

## Review me (hard-to-reverse choices; overrule early)
- **D-026 World centre** moved 250 m S / 50 m W of D-012 (data-driven framing); heights are
  orthometric, geoid not modelled
- **D-027 World builder**: merged static meshes, OSM instead of swissTLM3D, two detail levels
  tied to `sensor_mode`
- **D-023 Default sensor mode `lite`**: full mode holds real time only for 1 drone here
- **D-006 foxglove_bridge** (measured; idles at ~8 % of a core)
- D-022 Camera noise set as real pixel stddev (generator converts for Gazebo's shader)
- D-001 Version set: Ubuntu 24.04 + Jazzy + Harmonic + PX4 v1.18.0
- D-002 Repo layout (monorepo, PX4 cloned at a pinned tag)
- D-011..D-015 Section 0 defaults (world anchor and projector most worth checking)
- D-016 SITL runs without the ground-station-loss failsafe (`NAV_DLL_ACT=0`)

## Needs your eyes
- **Signature demo on the real screen:** run `./demo.sh` once with the projector (or
  `./demo.sh --replay` first, no simulator). Checked by me only in a headless 1920 × 1080 browser:
  press F11 / P for full screen (browsers allow it only after a key press); smoothness and fps on
  a real GPU browser; readability from the back row (`docs/PROJECTOR_CHECK.md`).
- **Demo length:** about 40 s to take-off and 6.4 min to the debrief, not the brief's ~3 min.
  Shorter needs a smaller area, a lower survey height or faster descent (D-046): your call.
- **Beat order:** the wind rises (sim ~80 s) before the drones reach their lanes (~100 s); if the
  story should be "survey, then wind", the wind event moves later in `scenarios/signature.yaml`.
- **Second banner wording:** 3 s after "Drone 3: Battery critical" a critical event
  "Drone 3: rtl -> failed" replaces it; it is engineer wording. Say if it should read e.g.
  "Drone 3: PX4 is landing it" (ground station event text; not changed during the checked runs).
- **Gazebo window (`./demo.sh --gazebo`):** the 3D view was checked by screenshot (Langnau
  overview; following drone 4); the window's panels and its look on a projector were not seen.
- **Replay opened mid-way:** a dashboard opened in the middle of a replay first lists
  "Drone k: Stale" warnings for a moment; harmless, but visible.
- **Mapbox token:** put `NEXT_PUBLIC_MAPBOX_TOKEN=...` in `dashboard/.env.local`, then
  `cd dashboard && npm run build`. Until then the dashboard shows the fallback map.
- **Does the 3D world match the satellite map?** Once the token is in, run `./demo.sh --gazebo` and
  compare the Gazebo view with the Mapbox satellite map around the drones (same buildings, forest
  edges, roads). Until then compare `docs/screenshots/phase3/gz_full_*.png` with
  `data/langnau/overview.png` or map.geo.admin.ch at 46.9368 N 7.7863 E.
- **swissALTI3D credit wording:** swisstopo asks for a product-specific source line for
  swissALTI3D that I could not find in English; check the German product page and update the
  attribution in `tools/build_world.py` if it differs from "© swisstopo".
- **Phase 3 pictures** (also in `swarmsim-screenshots/phase3/` on the Windows side), checked:
  overview from the south shows the whole square: forest-covered hills in front, the town with
  red roofs behind; town edge shows conifers in front of the town; the drones shot shows all six
  hovering over the open launch field with boxes (lite) beyond. Dashboard: photo map with 6 markers
  in 2 columns, badge and credits readable in both themes. Not seen: the full world at street
  level in motion; the terrain texture is blurry up close (2 m photo, SIM_VS_REALITY #19).
- **Dashboard on the real projector browser** (Windows): open http://localhost:3000 during
  `./demo.sh` and check readability from the back of the room; screenshots are in
  `docs/screenshots/phase2/` (also `swarmsim-screenshots/phase2/` on the Windows side).
- Phase 1 Gazebo view:
- **Checked by screenshot, 2026-12-10** (Phase 1 hover, GUI on, run passed: RMS 0.036 m).
  Captured with the Gazebo GUI's own Screenshot plugin (`/gui/screenshot` service), so the images
  are the 3D view only, without the window's toolbar and panels. Files: `docs/screenshots/phase1/`
  (and a copy in `swarmsim-screenshots/` on the Windows desktop project folder).
  | Shot | Time / state | What the image shows |
  |---|---|---|
  | a | 06:13:49, on ground | x500 centred on a plain grey plane, shadow directly under it, legs touching it |
  | b | 06:13:58, climbing | same drone, shadow now offset down-left and softer: it has left the ground |
  | c | 06:14:13, hovering | shadow far down-left, small and blurred: highest of the four |
  | d | 06:14:35, landing | shadow back closer and sharper than in c (d2 at 06:14:37: closer still) |
  - The camera follows the drone: it stays the same size in the centre of every frame, so height
    shows only through the shadow, not through the drone moving on screen.
  - No rendering glitches seen (no missing textures, flicker or black areas) in the five images.
  - Not shown by these shots: the window chrome, smoothness of motion, and the drone fully
    landed and disarmed (the last shot is 2 s before the landing finished).
- Still worth a live look by a person once: watch one run in the window for smoothness.

## Phase 1 acceptance (kept) (2026-12-10, logs/phase1/20261210-054515)

| Criterion | Measured (runs 1/2/3) | Target | Result |
|---|---|---|---|
| Arm + offboard via ROS 2 topics only | armed at 14.3 / 16.2 / 14.2 s sim | armed | pass |
| Altitude reached | 4.52 / 4.50 / 4.51 m after 6.9 s | 5 m ± 0.5 | pass |
| Hover 30 s, mean altitude | 4.99 / 4.99 / 4.99 m | 5 m ± 0.5 | pass |
| Hover position error RMS (3D) | 0.035 / 0.036 / 0.033 m | reported | — |
| Hover max altitude error | 0.14 / 0.14 / 0.14 m | ≤ 0.5 m | pass |
| Landed + disarmed | yes, 10.9–11.0 s | yes | pass |
| Full cleanup between runs | clean ×3 | no leftovers | pass |

## GPU gate (60 s each, vehicle on the ground; logs/phase1_gpu/)

| Measure | GUI on | Headless (2 runs) | Target |
|---|---|---|---|
| GL renderer in the gz process | D3D12 (NVIDIA GeForce RTX 3070) | same | not llvmpipe |
| Real-time factor | 1.00 | 0.999 / 0.999 | ≥ 0.8 |
| Camera 1280×720 (wall Hz) | 27.65 | 25.49 / 25.76 | 30 ± 20 % |
| LiDAR 16 ch 360° (wall Hz) | 9.95 | 9.70 / 9.77 | 10 ± 20 % |
| GPU util mean / max | 31 % / 59 % | 28 / 86 %, 23 / 62 % | — |
| VRAM max | 2.0 GB of 8 GB | 1.9 / 2.1 GB | — |
| CPU (whole WSL VM, 22 threads) | 6.1 % | 4.8 / 2.8 % | — |

**Verdict: go.** Fallback (lower sensor load) not needed. The camera's shortfall from 30 Hz is
Gazebo's 4 ms step grid plus some skipped frames headless; see `SIM_VS_REALITY.md` #4.

