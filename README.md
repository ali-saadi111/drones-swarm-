# swarmsim

A digital twin for testing autonomous quadcopter software before it flies: PX4 SITL (the same
firmware as the real drones) in Gazebo Harmonic, talking to your autonomy through ROS 2 Jazzy
over uXRCE-DDS, with a Next.js mission-control dashboard.

Scope: mapping, surveying and cooperative swarm flight.

**Status:** setup prep. See `docs/STATE.md`.

## Setup
1. Windows side: `docs/SETUP_WINDOWS.md`
2. Inside WSL2 Ubuntu 24.04: `./setup/bootstrap.sh`, then `./setup/verify_setup.sh`

Versions and why: `docs/VERSIONS.md`. Design choices: `docs/DECISIONS.md`.

## Running
Added as phases land (`./launch.sh scenarios/<name>.yaml`, `./demo.sh`, `./demo.sh --replay`).

## Extending
How to add worlds, scenarios and autonomy packages is documented as each part is built.
