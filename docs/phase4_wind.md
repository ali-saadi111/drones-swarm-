# Phase 4: hover with and without wind

One x500 hovering at 5 m, same flight twice (tools/phase4_wind.sh). Wind on: 8 m/s at 6.1 m
from 250 deg, log profile, MIL-F-8785C moderate Dryden turbulence, random 1-cosine gusts
(2/min, 4 m/s) plus one commanded 5 m/s gust. Error is the truth position against the
position at the start of a 70 s window that begins 10 s after reaching hover.

| Measure | Wind off | Wind on |
|---|---|---|
| Wind at drone, mean / max (m/s) | 0.0 / 0.0 | 9.2 / 16.1 |
| Drag force, mean / max (N) | 0.00 / 0.00 | 2.22 / 6.84 |
| Horizontal error RMS (m) | 0.04 | 0.94 |
| Horizontal error p95 / max (m) | 0.07 / 0.09 | 1.67 / 1.80 |
| Vertical error RMS / max (m) | 0.02 / 0.04 | 0.09 / 0.22 |
| Tilt mean (deg) | 0.2 | 13.0 |
| Tilt p95 / max (deg) | 0.3 / 0.4 | 23.2 / 27.5 |
| Roll+pitch rate RMS (deg/s) | 0.4 | 8.7 |

Samples: 1401 off, 1400 on (20 Hz). Plot: phase4_wind.png.

Runs: `~/dev/swarmsim/logs/swarm/20261210-090509-n1-lite`, `~/dev/swarmsim/logs/swarm/20261210-090716-n1-lite`
