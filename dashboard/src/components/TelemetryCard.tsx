'use client';
import type { Drone } from '@/lib/telemetry';
import { droneColor, droneInk, heightColor, HEIGHT_MAX_M, staleOpacity } from '@/lib/design';

export type Status = { level: 'ok' | 'caution' | 'critical'; word: string };

const ICON: Record<Status['level'], string> = { ok: '✓', caution: '▲', critical: '■' };

export function droneStatus(d: Drone, ageS: number | null): Status {
  if (ageS == null || ageS > 5) return { level: 'critical', word: 'No data' };
  // Phase 4: say why, from what PX4 itself reports (not from what was injected)
  const gpsLost = d.gnss_lost || (d.gps_age_s != null && d.gps_age_s > 2);
  if (d.motor_failure) return { level: 'critical', word: 'Motor failure' };
  if (gpsLost) return { level: 'critical', word: d.failsafe ? 'GPS lost · failsafe' : 'GPS lost' };
  if (d.failsafe) return { level: 'critical', word: 'Failsafe' };
  if (d.battery_pct != null && d.battery_pct < 15) return { level: 'critical', word: 'Battery low' };
  if (ageS > 1.5) return { level: 'caution', word: `Stale ${ageS.toFixed(0)} s` };
  if (d.battery_pct != null && d.battery_pct < 30) return { level: 'caution', word: 'Battery' };
  if (d.gps_fix != null && d.gps_fix < 3) return { level: 'caution', word: 'Weak GPS' };
  return { level: 'ok', word: 'OK' };
}

function num(v: number | null | undefined, digits: number) {
  return v == null || !Number.isFinite(v) ? '–' : v.toFixed(digits);
}
function coord(v: number | undefined, pos: string, neg: string) {
  return v == null ? '–' : `${Math.abs(v).toFixed(6)}° ${v >= 0 ? pos : neg}`;
}

export default function TelemetryCard({ d, ageS }: { d: Drone; ageS: number | null }) {
  const st = droneStatus(d, ageS);
  const altFrac = Math.min(1, Math.max(0, (d.alt_m ?? 0) / HEIGHT_MAX_M));
  return (
    <article className="card" style={{ opacity: staleOpacity(ageS) }} aria-label={`Drone ${d.id}`}>
      <header className="card-head">
        <span className="chip" style={{ background: droneColor(d.id), color: droneInk(d.id) }}>{d.id}</span>
        <span className="card-title">Drone {d.id}</span>
        <span className="role">{d.role === 'mapper' ? 'Mapper' : 'Scout'}</span>
        <span className={`status status-${st.level}`}>
          <span aria-hidden="true">{ICON[st.level]}</span> {st.word}
        </span>
      </header>
      <div className="card-body">
        <div className="alt-gauge" aria-hidden="true">
          <span style={{ height: `${altFrac * 100}%`, background: heightColor(d.alt_m) }} />
        </div>
        <div className="figures">
          <div className="fig"><span className="label">Altitude</span><span className="value">{num(d.alt_m, 1)}<small> m</small></span></div>
          <div className="fig"><span className="label">Speed</span><span className="value">{num(d.speed_ms, 1)}<small> m/s</small></span></div>
          <div className="fig"><span className="label">Battery{d.battery_src === 'model' ? ' (model)' : ''}</span><span className="value">{num(d.battery_pct, 0)}<small> %</small></span></div>
        </div>
        <dl className="rows">
          <dt>Mode</dt><dd>{d.mode ?? '–'} · {d.armed ? 'armed' : 'disarmed'}</dd>
          <dt>GPS</dt><dd>{coord(d.lat, 'N', 'S')}, {coord(d.lon, 'E', 'W')}</dd>
          <dt>Fix</dt><dd>{d.gps_age_s != null && d.gps_age_s > 2 ? `no data ${num(d.gps_age_s, 0)} s` : d.gps_fix != null && d.gps_fix >= 3 ? '3D' : d.gps_fix ? `${d.gps_fix}D` : 'none'} · {d.gps_sats ?? '–'} sats · {num(d.voltage_v, 1)} V{d.current_a != null ? ` · ${num(d.current_a, 0)} A` : ''}</dd>
          <dt>Roll / pitch</dt><dd>{num(d.roll_deg, 1)}° / {num(d.pitch_deg, 1)}° · yaw {num(d.yaw_deg, 0)}°</dd>
          <dt>Data age</dt><dd>{num(ageS, 1)} s</dd>
        </dl>
      </div>
    </article>
  );
}
