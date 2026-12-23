'use client';
// Camera thumbnail of the selected drone (1-9): JPEG from /dash/drone_k/image (never raw), aspect
// kept, never enlarged more than 2x, with the drone number and the frame's own sim time on it.
// "No signal" (no camera topic at all) and "Stalled" (topic there, frames stopped) look different.
import type { MutableRefObject } from 'react';
import type { Camera, Link } from '@/lib/telemetry';
import { droneColor, droneInk } from '@/lib/design';

const STALL_S = 3;

export default function CameraFeed({ cameras, camTopics, k, simT, paused, link }: {
  cameras: MutableRefObject<Map<number, Camera>>; camTopics: number[]; camTick: number; k: number;
  simT: number | null; paused: boolean; link: Link;
}) {
  const cam = cameras.current.get(k);
  const has = camTopics.includes(k);
  const age = cam && simT != null ? simT - cam.stamp : null;
  let state: { cls: string; text: string } | null = null;
  if (link !== 'live') state = { cls: 'critical', text: '■ Offline: no connection to the simulator' };
  else if (!has) state = { cls: 'nosignal', text: `No signal: drone ${k} has no camera feed` };
  else if (!cam) state = { cls: 'muted', text: 'Waiting for the first frame…' };
  else if (paused) state = { cls: 'muted', text: 'Paused' };
  else if (age != null && age > STALL_S) state = { cls: 'caution', text: `▲ Stalled: last frame ${age.toFixed(0)} s ago` };
  const stalled = state?.cls === 'caution';
  return (
    <section className="camera" aria-label={`Camera, drone ${k}`} data-essential data-state={state?.cls ?? 'live'}>
      <h2 className="panel-title">Camera <span className="muted">drone {k}</span></h2>
      <div className={`camera-frame${!cam || !has ? ' empty' : ''}`}>
        {cam && has && (
          // eslint-disable-next-line @next/next/no-img-element -- a blob: URL updated 2x/s, not a static asset
          <img src={cam.url} alt={`Drone ${k} camera at sim time ${cam.stamp.toFixed(1)} s`}
            style={{ maxWidth: `${cam.w * 2}px`, maxHeight: `${cam.h * 2}px`, opacity: stalled ? 0.45 : 1 }} />
        )}
        {cam && has && (
          <div className="camera-tag">
            <span className="chip small" style={{ background: droneColor(k), color: droneInk(k) }}>{k}</span>
            <span>t = {cam.stamp.toFixed(1)} s</span>
          </div>
        )}
        {state && <p className={`camera-state ${state.cls}`} role="status">{state.text}</p>}
      </div>
    </section>
  );
}
