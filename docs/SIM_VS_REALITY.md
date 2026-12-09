# Simulation vs reality (honesty log)

Every approximation goes here: what is simulated, what is faked, how far it likely differs.
Entries are added as each phase builds something. Severity: **low / medium / high** impact on
whether results transfer to a real drone.

| # | Area | What the simulator does | Reality | Impact | Phase |
|---|---|---|---|---|---|
| 1 | Platform | Gazebo GPU rendering runs through WSLg / Mesa D3D12, not an officially tested platform | n/a (affects sim speed and sensor rates, not physics) | medium until Phase 1 measures it | 1 |
| 2 | Timing | PX4 SITL runs in lockstep with Gazebo; when real-time factor < 1 the whole world slows down together | Real hardware never slows down; compute deadlines are real | medium: autonomy that is too slow for real time can look fine in sim | 1 |
| 3 | Comms | All ROS 2 traffic on one machine is lossless and near-instant unless routed through our comms emulation layer | Radios lose, delay and reorder packets | high until Phase 4 comms layer exists | 4 |
