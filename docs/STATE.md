# STATE

_Last updated: 2026-12-10 (Phase 2 done; Phase 3 World next)_

## Where we are
**Phase 2 — Multi-drone, sensors, thin dashboard: done.** N drones from one config value, each
its own PX4 under `/drone_k`, flying together; camera + LiDAR + flight-controller sensors on rate
with measured noise; foxglove_bridge chosen; projector dashboard live.

| Phase | Status |
|---|---|
| 0 Setup prep | done |
| 1 Environment | done: hover 3/3, GPU gate go |
| 2 Multi-drone, sensors, dashboard | **done** (one item under review: D-023 lite default) |
| 3 World | next |
| 4–8 | not started |

## Phase 2 acceptance (2026-12-10)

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
- `tools/demo.sh` (Phase 2 demo, below); `tools/swarm.sh` (any N, mode, `--test hover`,
  `--dashboard`, `--with/--then CMD`); cleans up everything on exit or Ctrl-C.
- `tools/swarm_config.py`: swarm.yaml + sensors.yaml → per-drone models, bridge list, swarm.json.
- `tools/measure.sh`, `tools/bench.sh`, `tools/bridge_compare.sh`, `tools/dash_capture.sh`.
- ROS 2: `hover_test` (now `ns`, `sys_id`), `sensor_check`, `dashboard_feed`, `sensor_rates`.
- `dashboard/`: Next.js 16 + TypeScript, production build, Inter self-hosted (@fontsource),
  dark/light (T), scale (+/−, saved), fallback map, `npm run shots|fps|bridge-compare`.
- Phase 1 tools unchanged (`phase1_hover.sh`, `phase1_gpu_gate.sh`).

## What is broken / unverified
- **Full sensor mode with 4–6 drones misses real time on this PC** (D-023; review it).
- **Mapbox path unverified:** `dashboard/.env.local` does not exist, so only the fallback grid
  map has been seen. The Mapbox code (satellite basemap, same markers) has never run.
- Dashboard measured only in headless Chromium in WSL; not yet on the Windows projector browser.
- The shot checker flags one element per card as overflowing by < 1 px at 1920×1080; nothing is
  visibly cut off in the screenshots.
- Map markers are drawn on canvas, so axe does not check them; their colours have dark + white
  outlines by design, not by measurement.
- Battery holds at 50 % and GPS has no noise (SIM_VS_REALITY #11, #12).

## Resume
```bash
cd ~/dev/swarmsim && ./setup/verify_setup.sh && tools/build_ws.sh && tools/swarm.sh --drones 4 --headless --test hover
```
Then, in Claude Code: `Continue from docs/STATE.md`.

## Phase 2 demo checkpoint
**One command** (inside Ubuntu-24.04, from `~/dev/swarmsim`), then open
**http://localhost:3000** in a browser on Windows (F11 for full screen):
```bash
tools/demo.sh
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
- **D-023 Default sensor mode `lite`**: full mode holds real time only for 1 drone here
- **D-006 foxglove_bridge** (measured; idles at ~8 % of a core)
- D-022 Camera noise set as real pixel stddev (generator converts for Gazebo's shader)
- D-001 Version set: Ubuntu 24.04 + Jazzy + Harmonic + PX4 v1.18.0
- D-002 Repo layout (monorepo, PX4 cloned at a pinned tag)
- D-011..D-015 Section 0 defaults (world anchor and projector most worth checking)
- D-016 SITL runs without the ground-station-loss failsafe (`NAV_DLL_ACT=0`)

## Needs your eyes
- **Mapbox token:** put `NEXT_PUBLIC_MAPBOX_TOKEN=...` in `dashboard/.env.local`, then
  `cd dashboard && npm run build`. Until then the dashboard shows the fallback grid.
- **Dashboard on the real projector browser** (Windows): open http://localhost:3000 during
  `tools/demo.sh` and check readability from the back of the room; screenshots are in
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

