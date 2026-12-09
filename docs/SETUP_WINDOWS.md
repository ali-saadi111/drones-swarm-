# Windows 11 setup (do this once, before `setup/bootstrap.sh`)

Everything here happens on Windows. It takes about 20 minutes plus downloads. When it is
done, the rest of the project runs inside WSL2 Ubuntu 24.04 and needs nothing more from Windows.

## 1. NVIDIA driver (Windows side only)

1. Install the latest **Game Ready or Studio driver** for the RTX 3070 Ti from
   https://www.nvidia.com/Download/index.aspx. Current Windows drivers include WSL2 GPU support.
2. **Do not install any NVIDIA Linux display driver inside WSL.** The Windows driver is passed
   through to WSL (`/usr/lib/wsl/lib`). A Linux driver inside WSL overwrites that and breaks it.
   (NVIDIA, *CUDA on WSL User Guide*: https://docs.nvidia.com/cuda/wsl-user-guide/index.html)
3. Optional but recommended: *Settings → System → Display → Graphics → Hardware-accelerated
   GPU scheduling* **On**, then reboot.

## 2. WSL2 + Ubuntu 24.04

In **PowerShell (as Administrator)**:

```powershell
wsl --update
wsl --install -d Ubuntu-24.04
wsl --version          # WSL 2.x and a WSLg version line must appear
wsl -l -v              # Ubuntu-24.04 must show VERSION 2
```

If you already have another Ubuntu in WSL, keep it; this project uses a separate
`Ubuntu-24.04` distro (see `docs/VERSIONS.md` for why 24.04).

Open **Ubuntu 24.04** from the Start menu, create your Linux user, then check the GPU:

```bash
nvidia-smi                       # must list the RTX 3070 Ti
```

## 3. `.wslconfig` (memory, CPUs, swap)

Run `setup/make_wslconfig.ps1` in PowerShell. It reads your CPU threads and RAM and writes
`%USERPROFILE%\.wslconfig` (or `.wslconfig.swarmsim` beside an existing one, which it never
overwrites). The rule: memory = RAM − 8 GB, processors = threads − 2, swap 16 GB. Result:

```ini
[wsl2]
memory=<RAM-8>GB
processors=<threads-2>
swap=16GB
guiApplications=true
localhostForwarding=true

[experimental]
autoMemoryReclaim=gradual
sparseVhd=true
```

Why these settings (key names checked against
https://learn.microsoft.com/en-us/windows/wsl/wsl-config):

- Each drone is its own PX4 process plus its sensors in one Gazebo server, so CPU threads and
  RAM limit the swarm as much as the GPU. WSL's default is 50 % of RAM, which is too little.
- We keep **NAT** (the default) rather than `networkingMode=mirrored`. All ROS 2 traffic stays
  inside WSL, and NAT with localhost forwarding is the better-tested path for reaching the
  dashboard from a Windows browser. Recorded in `DECISIONS.md` (D-007).

Apply it from PowerShell: `wsl --shutdown`, then reopen Ubuntu.

## 4. Get the repo into the Linux filesystem

Inside Ubuntu (not under `/mnt/c`, which is far slower for builds):

```bash
mkdir -p ~/dev && cd ~/dev
# the swarmsim repo goes here, e.g. ~/dev/swarmsim
```

## 5. Run the bootstrap

```bash
cd ~/dev/swarmsim
./setup/bootstrap.sh          # asks for your sudo password once; 20-40 min
```

Then from PowerShell: `wsl --shutdown`, reopen Ubuntu, and:

```bash
cd ~/dev/swarmsim
./setup/verify_setup.sh       # one row per check; Claude re-runs and reads this too
```

## 6. Power and display, before any demo or benchmark

- Laptop plugged in; Windows power mode **Best performance**.
- If the laptop has both integrated and NVIDIA graphics: *Settings → System → Display →
  Graphics*, set your browser to **High performance** so the dashboard renders on the
  RTX 3070 Ti. (Gazebo in WSL is pointed at NVIDIA by `MESA_D3D12_DEFAULT_ADAPTER_NAME` in
  `setup/env.sh`.)
- Projector setup is covered later in `docs/PROJECTOR_CHECK.md`.

## Known risk

Gazebo GPU rendering under WSLg is **not an officially tested platform** for Gazebo or PX4.
It goes through Mesa's D3D12 driver and can silently fall back to software rendering
(`llvmpipe`). Phase 1 checks this explicitly and measures real-time factor and sensor rates
before anything else is built on it.
