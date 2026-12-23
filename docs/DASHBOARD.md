# Dashboard (Phase 6)

Next.js 16 production build in `dashboard/`, served on http://localhost:3000; data over one
WebSocket (foxglove_bridge, port 8765) from the topics in `docs/INTERFACE.md` → "Dashboard". The
same UI shows a live run and a replay of a recorded one.

## Run it
| What | Command |
|---|---|
| Live demo: drones wait, you plan the mission in the dashboard | `tools/phase6_demo.sh` (add `DASH_RECORD=1` to record a bag) |
| Phase 5 demo (survey + failures, autonomous start) | `tools/phase5_demo.sh` (`DASH_RECORD=1` too) |
| Replay a recorded run (no simulator) | `tools/replay.sh logs/swarm/<run>/bag [--rate 2] [--paused]` |
| Projector check | http://localhost:3000/calibrate, then `docs/PROJECTOR_CHECK.md` |
| Checks | `cd dashboard && npm run typecheck && npm run lint && npm run verify` (needs `tools/replay.sh BAG --paused`) |

Demos use the production build only (`npm run build`; the launch scripts refuse to start without
one). Fonts (Inter for text, IBM Plex Mono for figures and times, both @fontsource) and icons (Unicode glyphs) are self-hosted; nothing is loaded from
the internet except Mapbox tiles when a token is set.

## Screen
- **Top bar**: mission type and state, sim time, coverage, drones airborne (key figures), paused
  tag, link state (Live / Connecting / Offline; in a replay the pill reads "Replay · bag · rate").
- **Map (2D)** — fallback basemap (the world's own aerial photo + buildings, labelled "Fallback
  map") unless `dashboard/.env.local` has `NEXT_PUBLIC_MAPBOX_TOKEN`. Drawn on canvas, every
  frame, positions interpolated between the 4 Hz telemetry samples: map cells coloured by height,
  photo footprints, per-drone survey partitions (dashed outline in the drone's colour + number,
  redrawn when lanes are re-allocated), survey area, planned paths (cased, through the remaining
  lanes), trails (120 s, cased), fixed-size numbered markers with a heading tick and altitude tag,
  wind indicator (arrow points where the wind blows to; text says where it comes from), height
  legend, scale bar, data credits.
- **3D view (M)** — three.js, antialias on, DPR ≤ 2, dark neutral background, 20 m ground grid,
  merged map as points coloured by height (point size = map cell × the +/− scale), drones as
  fixed-size numbered sprites with a stem to the ground, trails, survey area. Drag to orbit.
- **Telemetry cards** — altitude, speed, battery (model), mode and arming, GPS fix / satellites /
  accuracy, attitude, health (the active failure: critical battery, PX4 faults and failsafe, injected
  failures), short status pill with icon (full text in its label), autonomy state. Altitude on the
  ground shows 0 m when PX4's estimate is slightly negative (display only; `alt_m` in telemetry is
  unchanged). Click or 1–9 selects.
- **Camera** — selected drone's JPEG (320 px, 2 Hz), aspect kept, never shown larger than 2× its
  pixels, drone number + sim time of the frame on it. States: *Offline*, *No signal* (the drone has
  no camera topic, dashed), *Waiting for the first frame*, *Paused*, *Stalled* (no frame for 3 s of
  sim time while the sim runs, dimmed, ▲).
- **Events** — newest first, with severity word and icon: drone status changes, autonomy state
  changes, lane done / re-allocated, environment injections, sim paused / resumed, mission
  commands. Critical ones also raise the full-width **banner** (≥ 12 s or until Enter).
- **Timeline** — warning/critical markers along sim time (live) or along the bag (replay, with
  play/pause and a scrubber).
- **Mission panel (N)** — draw a survey area (two corners, lanes north–south, sides 40–600 m) or
  formation waypoints on the map, height, pick drones, *Assign and start* (only while the drones
  wait in standby), *Pause* (flying drones hold position), *Resume*, *Abort…* (confirm; drones
  return and land). The panel covers the side column so the map stays clickable.
- **Scenario panel (S)** — weather and failure injection (Phase 4), live only.
- **Pre-flight checklist (C)** — 11 real checks run one after another (link, telemetry fresh, GPS,
  position, battery, PX4 health, ground station, agents, environment, cameras, sim running); a line
  says "Not checked yet" until its check has run, then the result with the reason.
- **Debrief (D)** — six figures: coverage, flight time, drones landed, closest pair, photos,
  critical events (+ re-allocations). Opens by itself once when every drone has landed or failed.
- **Presenter mode (P)** — full screen, cursor hidden after 3 s still, no scrollbars, all text
  ≥ 20 px at 1080p (scaled with the window height), key figures ≥ 48 px, 4 % safe area, secondary
  card rows hidden, nothing animates. **/calibrate** + `docs/PROJECTOR_CHECK.md` for the room.
- Every panel has its own loading / empty / stale / offline wording (checked by `npm run verify`).

## Keys
1–9 select drone · F follow camera · M 2D/3D · Space pause/resume · P presenter · T theme ·
+/− size (saved) · N mission · S scenario · C checklist · D debrief · Enter acknowledge · ? help ·
Esc close. Ignored while typing in a field. Space is handled before the browser: it never scrolls
the page or presses a focused button.

**Space pauses the simulation itself** (Gazebo world control, through `/swarm/sim_control`), not
just the view: measured that pausing Gazebo neither trips PX4 failsafes nor breaks lockstep
(DECISIONS D-037). In replay, Space pauses the replay.

## Replay (DECISIONS D-036)
`DASH_RECORD=1` records the dashboard topics (minus the point clouds) to `$RUN_DIR/bag` (MCAP).
`tools/replay.sh` plays it back on the original topics through the same bridge; the dashboard
shows "Replay · <run>" and the timeline becomes a scrubber. A seek re-sends every event up to that
point and the latest environment / sim state / map preview, so panels are complete after a jump.

## Frame rate (1920 × 1080, 6-drone sim running)
| Browser | 2D map | 3D view | Note |
|---|---|---|---|
| Windows Chrome 156, RTX 3070 (Claude app browser pane) | 31–32 fps | 31 fps | = the pane's own requestAnimationFrame rate (32.4 fps with an empty callback); map draw 4.6 ms/frame mean, p95 5.8 ms |
| Headless Chromium in WSL, SwiftShader (software GL) | 2–10 fps | — | shares the CPU with the simulator; not a presentation setup |

Dashboard-side limits already in place: DPR capped at 2, ≤ 6000 map cells in the preview (the
ground station coarsens its grid to stay inside that), 120 s trails. Sim fidelity is never reduced
for the dashboard.

## Mapbox
With `dashboard/.env.local` → `NEXT_PUBLIC_MAPBOX_TOKEN` the map uses Mapbox GL; the token is read
only from there and never printed or committed. Without it (the state on this machine) the local
fallback basemap is used and labelled as such. For recordings only, `localStorage
dash.basemapLabel = 'neutral'` names the imagery instead ("Local basemap · swisstopo imagery");
the demo video uses it, the app's default label stays "Fallback map (no Mapbox token)". **No tile caching**: Mapbox Product Terms
(20 Oct 2026) §2.8.1 allow caching map content only on the end user's device, up to 30 days, filled
directly from the Mapbox APIs, and §1.9 forbids otherwise downloading, caching or storing it; so
the dashboard relies on the browser's own cache and never pre-downloads or proxies tiles.
