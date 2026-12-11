# Projector check (5 minutes, before every demo)

Do this on the projector itself, in the browser you will present with, with the room lights as they
will be. Open **http://localhost:3000/calibrate** (production build: `tools/phase6_demo.sh` or
`tools/replay.sh`). On that page: **T** switches theme, **F** goes full screen.

| # | Look at | Good | If not | Fix |
|---|---|---|---|---|
| 1 | Resolution line at the top | 1920 × 1080 CSS px, ratio 1 | other numbers | set the laptop output to the projector's native resolution; browser zoom 100 % (Ctrl-0) |
| 2 | Dashed safe-area frame | all four sides fully visible | a side cut off | projector zoom / keystone to "fit"; turn off overscan on the laptop or projector |
| 3 | Grey steps 0–100 | 11 different steps | dark steps merge | **T** (light theme) for bright rooms; projector brightness up |
| 3b | | | bright steps merge | projector contrast / brightness down, "dynamic contrast" off |
| 4 | Drone colours 1–6 | six different discs | two look alike | projector colour mode "presentation"/"sRGB", not "vivid"; the numbers on every marker still identify drones |
| 5 | Status colours + critical banner | ✓ ▲ ■ ● all readable, banner text white on red | washed out | projector colour mode as in 4; the icons carry the meaning anyway |
| 6 | Height ramp | smooth blue → white, no bands | bands | projector gamma "2.2" / "standard", dynamic contrast off |
| 7 | 20 px sample from the back row | readable | not readable | go to the dashboard, **P** (presenter mode, text ≥ 20 px at 1080p), then **+** until it is; the size is kept |
| 8 | 48 px figures from the back row | easy to read | — | **+** as in 7 |
| 9 | 1 px lines | sharp, no moiré | blurry | projector focus |
| 9b | | | colour fringes or moiré | keystone off, native resolution (1) |

Then on the dashboard (http://localhost:3000):

| # | Do | Expect | Fix |
|---|---|---|---|
| 10 | **P** | full screen, no scrollbars, cursor gone after 3 s | if the browser refuses full screen, F11 |
| 11 | **C** (pre-flight checklist) | every line ✓ or an explained ■/▲ | read the line: it names the cause (link, telemetry, PX4 health, agents, cameras, …) |
| 12 | **?** | keyboard help readable | **+** |
| 13 | **Space** twice | "Sim paused" tag appears, then goes | nothing happens: the feed is not running (`tools/dashboard_feed.sh` / `--feed`) |

Keys: 1–9 select drone · F follow · M 2D/3D · Space pause · P presenter · T theme · +/− size ·
N mission · S scenario · C checklist · D debrief · Enter acknowledge banner · ? help · Esc close.
