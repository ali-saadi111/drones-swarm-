# Simulation vs reality (honesty log)

Every approximation goes here: what is simulated, what is faked, how far it likely differs.
Entries are added as each phase builds something. Severity: **low / medium / high** impact on
whether results transfer to a real drone.

| # | Area | What the simulator does | Reality | Impact | Phase |
|---|---|---|---|---|---|
| 1 | Platform | Gazebo renders through WSLg → Mesa D3D12 → Windows NVIDIA driver (not a platform PX4 or Gazebo test on). Measured 2026-12-10: Gazebo's Ogre reports `D3D12 (NVIDIA GeForce RTX 3070)`, OpenGL 4.6; RTF 1.0 with camera + 3D LiDAR, GUI on or off | n/a: affects sim speed and sensor rates, not physics | low (measured; re-check when swarm size grows) | 1 |
| 2 | Timing | PX4 SITL runs in lockstep with Gazebo. If RTF drops below 1, sim time slows and PX4 and sensors slow with it, so controllers still look stable. ROS 2 nodes on `use_sim_time` see the same slow clock; anything on wall time (dashboard, network) does not | Real hardware never slows down; compute deadlines are real | medium: autonomy too slow for real time can look fine in sim. Mitigation: every run reports RTF; results below 0.8 are flagged | 1 |
| 3 | Comms | All ROS 2 traffic on one machine is lossless and near-instant unless routed through our comms emulation layer | Radios lose, delay and reorder packets | high until Phase 4 comms layer exists | 4 |
| 4 | Sensor timing | Gazebo fires sensors on its 4 ms physics step. A 30 Hz camera gets ~27.7 Hz with the GUI and ~25.6 Hz headless (some frames skipped); the 10 Hz LiDAR gets 9.7–9.95 Hz | A real camera runs at its own fixed rate with its own jitter | low: rates are within 15 % of target and measured on every gate run; consumers must not assume an exact frame rate | 1 |
| 5 | Failsafes | `NAV_DLL_ACT=0` in SITL (no ground-station link loss failsafe, D-016) | A real vehicle normally has a GCS/telemetry-loss action configured | medium until Phase 4 models link loss; flight cards must set the real value | 1 |
| 6 | Rendering | WSLg composites the Gazebo window through RDP; GUI frame rate on screen can be lower than the sensor render rate | n/a (display only) | low | 1 |
