# Remaining brief (Phases 7–8, signature demo, deliverables)

Saved 2026-12-11 from the coordinator's message so later sessions have it. Wording kept close
to the original; this is the reference for what "done" means for the rest of the project.

## Section 9 — Testing, logging, repeatability
- Scenario files (YAML) define world, drone count, start positions, weather, scripted failures,
  mission, random seed.
- "Repeatable": PX4 + Gazebo + ROS 2 across many processes is not bit-for-bit deterministic.
  The same seed must give identical INPUTS (randomized parameters, wind sequence, failure times,
  comms drops). Outcomes vary slightly. Run each showcase scenario three times and report the
  spread of the metrics.
- Record everything to ROS 2 bags (full bags out of git).
- Metrics per run: mission completion, coverage %, map quality (scored against the world's
  ground-truth geometry; define the formula), flight time, energy used, min separation /
  near-misses / collisions, time-to-recover after each failure.
- Batch runner: run a set of scenarios headless, output a comparison report.
- Domain randomization: vary wind, sensor noise, mass, battery, latency within configurable ranges.

**Phase 7 acceptance:** same seed gives identical inputs (diff shown); metrics computed; ten
randomized runs complete unattended and the batch report is generated. Demo: ten randomized runs
with a comparison table. Also: showcase scenarios × 3 with spread.

## Phase 8 — docs/SIM_TO_REAL.md
How to move the autonomy onto real PX4 quadcopters with a companion computer (Jetson /
Raspberry Pi): wiring and uXRCE-DDS over serial or Ethernet, parameters to re-tune, sensor
calibration, replacing the comms emulation layer with real radios, safety (geofence, RC
override, failsafes, kill switch; NAV_DLL_ACT (D-016) must be restored on real hardware), staged
test plan (bench props off, tethered, single drone, swarm), local flight regulations as a
checklist item for the person to fill in, and every known sim-vs-reality gap (link
SIM_VS_REALITY.md).

## Section 11 — Signature demo (must exist by the end)
`./demo.sh` launches a polished showcase scenario (fixed seed, ~3 min), Gazebo headless,
production dashboard build opening in presenter mode. `./demo.sh --gazebo` also opens the Gazebo
window with a demo GUI config (side panels closed, overview/follow camera preset, window sized
for the projector, lighting that makes the drones stand out; list what the person should see
under Needs your eyes). Beats:
1. pre-flight checklist runs, all ready;
2. six drones take off in formation over the geo-referenced world;
3. survey area loads from the scenario file (`./demo.sh --draw` lets the person draw it live,
   not repeatable);
4. swarm splits the area, starts mapping, 3D map grows;
5. wind picks up, wind indicator changes, attitude readouts show drones leaning;
6. at t ≈ 90 s drone 3 gets a CRITICAL BATTERY failure, PX4's failsafe lands it, alert banner
   fires, remaining drones re-allocate, partitions redraw;
7. mission completes, debrief card appears.

Each beat readable from the back of the room. A second scenario `scenarios/motor_failure.yaml`
shows full motor loss honestly (not in the polished demo). A recorded bag of the signature run
ships with the repo so `./demo.sh --replay` works: only dashboard topics, downsampled,
< ~200 MB, Git LFS.

## Section 12 — Deliverables
Clean repo; README covering setup, running, adding new worlds / scenarios / autonomy packages.
One-command launch: `./launch.sh scenarios/<name>.yaml`, `./demo.sh`, `./demo.sh --replay`.
Docs: STATE, INTERFACE, DECISIONS, VERSIONS, SIM_VS_REALITY, SIM_TO_REAL, PROJECTOR_CHECK.
Comments and docs for someone who will extend it.

## Order and reporting
Finish Phase 7, then Phase 8, then the signature demo + deliverables check (run `./demo.sh`
end to end 3 times and report each beat verified from logs / screenshots that were opened).
Report each as it passes. Final report: a checklist of every brief requirement with status and
evidence, plus the remaining Needs-your-eyes list.
