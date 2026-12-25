'use client';
// The selected drone (1-9 or a click on its card): its camera (JPEG from /dash/drone_k/image,
// with the frame's own sim time) and the details that don't fit on a card: mode and tilt, GPS
// quality, attitude, PX4 health and the failures injected right now. "No signal" (no camera topic)
// and "Stalled" (frames stopped) read differently.
import type { MutableRefObject } from 'react';
import type { Camera, Drone, EnvState, Link } from '@/lib/telemetry';
import { activeFailures, health } from '@/lib/status';
import { num } from './DroneCard';

const STALL_S = 3;

function gpsQuality(d: Drone) {
  if (d.gps_age_s != null && d.gps_age_s > 2) return `no data for ${num(d.gps_age_s, 0)} s`;
  const fix = d.gps_fix != null && d.gps_fix >= 3 ? '3D fix' : d.gps_fix ? `${d.gps_fix}D fix` : 'no fix';
  return `${fix} · ${d.gps_sats ?? '–'} sats · ±${num(d.gps_eph_m, 1)} m`;
}

export default function Spotlight({ d, k, cameras, camTopics, simT, paused, link, env }: {
  d: Drone | undefined; k: number; cameras: MutableRefObject<Map<number, Camera>>; camTopics: number[]; camTick: number;
  simT: number | null; paused: boolean; link: Link; env: EnvState | null;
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
  // the active failure by name: critical battery, then PX4's own flags, then what was injected
  const hl = d ? [...(d.battery_pct != null && d.battery_pct < 15 ? ['battery critical'] : []), ...health(d).map((h) => `PX4: ${h}`)] : [];
  const fails = activeFailures(env, k);
  return (
    <section className="spot" aria-label={`Drone ${k}: camera and details`} data-essential data-state={state?.cls ?? 'live'}>
      <div className="spot-cam">
        {cam && has && (
          // eslint-disable-next-line @next/next/no-img-element -- a blob: URL updated 2x/s
          <img src={cam.url} alt={`Drone ${k} camera at sim time ${cam.stamp.toFixed(1)} s`} style={{ opacity: state?.cls === 'caution' ? 0.45 : 1 }} />
        )}
        {cam && has && <span className="tag">Camera · t = {cam.stamp.toFixed(1)} s</span>}
        {state && <p className={`state ${state.cls}`} role="status">{state.text}</p>}
      </div>
      <div className="spot-info">
        <span className="label-up">Selected · key {k}</span>
        <h3 className="display">Drone {k}</h3>
        {d ? (
          <dl>
            <dt>Mode</dt><dd>{d.mode ?? '–'} · {d.armed && (d.alt_m ?? 0) > 3 && d.roll_deg != null && d.pitch_deg != null
              ? `tilt ${Math.round(Math.hypot(d.roll_deg, d.pitch_deg))}°` : d.armed ? 'armed' : 'disarmed'}</dd>
            <dt>GPS</dt><dd>{gpsQuality(d)}</dd>
            <dt>Attitude</dt><dd>roll {num(d.roll_deg, 0)}° · pitch {num(d.pitch_deg, 0)}° · yaw {num(d.yaw_deg, 0)}°</dd>
            <dt>Health</dt>
            <dd className={hl.length ? 'status-critical' : fails.length ? 'status-caution' : ''}>
              {hl.length || fails.length ? [...hl, ...fails.map((f) => `injected: ${f}`)].join(' · ') : 'no faults'}
            </dd>
          </dl>
        ) : <p className="muted">No telemetry for this drone.</p>}
      </div>
    </section>
  );
}
