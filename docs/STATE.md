# STATE

_Last updated: 2026-12-10 (Phase 1 done, waiting for go-ahead on Phase 2)_

## Where we are
**Phase 1 — Environment: done.** PX4 v1.18.0 SITL flies the x500 in Gazebo Harmonic, commanded
only over ROS 2 Jazzy (uXRCE-DDS). The GPU gate passed with the GUI on and headless.

| Phase | Status |
|---|---|
| 0 Setup prep | done: bootstrap ran on the machine, `verify_setup.sh` 16/16 |
| 1 Environment | **done**: hover acceptance 3/3, GPU gate go (GUI + headless) |
| 2–8 | not started (Phase 2 waits for the go-ahead) |

## Phase 1 acceptance (2026-12-10, logs/phase1/20261210-054515)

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

## What works
- `tools/phase1_hover.sh [--headless] [--runs N]`: agent + PX4 SITL (spawns Gazebo) + `/clock`
  bridge + `hover_test`, then full cleanup. Exits 0 only if every run passed.
- `tools/phase1_gpu_gate.sh [--headless] [--duration 60]`: x500 + camera + 3D LiDAR, bridged to
  ROS 2, prints the gate table as JSON.
- `tools/build_ws.sh`: clones px4_msgs v1.18.0 if missing, builds the workspace.
- `ros2_ws/src/swarmsim_bringup`: `hover_test`, `sensor_rates` nodes.

## What is broken / unverified
- GPU gate measured with one vehicle on the ground; flying and multi-vehicle load come in Phase 2.
- The Gazebo 3D view was checked by screenshot on 2026-12-10 (see Needs your eyes); a person has not watched it live yet.

## Resume
```bash
cd ~/dev/swarmsim && ./setup/verify_setup.sh && tools/build_ws.sh && tools/phase1_hover.sh --runs 1
```
Then, in Claude Code: `Continue from docs/STATE.md`.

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
- D-001 Version set: Ubuntu 24.04 + Jazzy + Harmonic + PX4 v1.18.0 (confirmed working in Phase 1)
- D-002 Repo layout (monorepo, PX4 cloned at a pinned tag instead of a submodule)
- D-006 WebSocket bridge (decided after Phase 2 measurements)
- D-011..D-015 Section 0 defaults (world anchor and projector are the ones most worth checking)
- D-016 SITL runs without the ground-station-loss failsafe (`NAV_DLL_ACT=0`)

## Needs your eyes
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