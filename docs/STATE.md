# STATE

_Last updated: 2026-12-09 (setup prep, before Phase 1)_

## Where we are
**Phase 0 — setup prep.** Drafted, not yet run on the target machine.
Section 0 values: defaults chosen (D-011..D-015) after you said "do what's recommended".

| Phase | Status |
|---|---|
| 0 Setup prep | drafted: versions pinned, bootstrap + Windows notes written |
| 1 Environment | not started (waiting on the bootstrap run, which needs your sudo password) |
| 2–8 | not started |

## What works
- Version set chosen from official docs (`docs/VERSIONS.md`).
- `setup/bootstrap.sh`, `setup/verify_setup.sh`, `setup/env.sh` written; syntax-checked only.
  **Not yet executed on Ubuntu 24.04 / WSL2.**

## Machine (measured 2026-12-09)
i7-13700F (24 threads), 32 GB RAM, RTX 3070 8 GB (driver 610.88), WSL 3.0.5 / WSLg 1.0.79,
640 GB free on C:. Only docker-desktop distro present; Ubuntu-24.04 to be installed.
Proposed `.wslconfig.swarmsim`: 24 GB / 22 processors / 16 GB swap (existing .wslconfig untouched).

## What is broken / unverified
- Nothing has run on the real machine yet.
- `.wslconfig` memory/processors are placeholders until CPU/RAM is known.

## Resume
```bash
cd ~/dev/swarmsim && ./setup/verify_setup.sh
```
Then, in Claude Code: `Continue from docs/STATE.md`.

## Section 0 (defaults, see DECISIONS.md)
- CPU / RAM: measured on the machine by `setup/make_wslconfig.ps1` (D-011)
- World anchor: Langnau im Emmental edge, ≈46.939 N 7.787 E, 1.5 × 1.5 km (D-012)
- Claude Code: Remote Control on Windows calling `wsl.exe` (D-013)
- Projector: 1920×1080 16:9, dim room, dark theme default (D-014)
- Screens: mirrored (D-015)
- Mapbox token: you place it in `dashboard/.env.local` as `NEXT_PUBLIC_MAPBOX_TOKEN` (never committed, never printed)

## Review me (hard-to-reverse choices; overrule early)
- D-001 Version set: Ubuntu 24.04 + Jazzy + Harmonic + PX4 v1.18.0 (PX4's ROS 2 page still says Humble/22.04)
- D-002 Repo layout (monorepo, PX4 cloned at a pinned tag instead of a submodule)
- D-006 WebSocket bridge (decided after Phase 2 measurements)
- D-011..D-015 Section 0 defaults (world anchor and projector are the ones most worth checking)

## Needs your eyes
- (none yet)
