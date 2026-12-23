'use client';
// One drone: status word (from PX4's own flags), altitude / speed / battery, then mode, what the
// autonomy is doing, GPS quality, attitude, PX4 health and the failures injected right now.
import type { Alert, Drone, EnvState, PreviewDrone } from '@/lib/telemetry';
import { droneColor, droneInk, heightColor, staleOpacity } from '@/lib/design';
import { activeFailures, activity, droneStatus, health, ICON } from '@/lib/status';

function num(v: number | null | undefined, digits: number) {
  if (v == null || !Number.isFinite(v)) return '–';
  const s = v.toFixed(digits);
  return /^-0(\.0+)?$/.test(s) ? s.slice(1) : s;               // no "-0" 
}

// The pill keeps to a few words so it fits the card at every size; the full status is in its
// title / label, and the Health row carries the detail (failsafe, what PX4 is doing).
function pill(word: string) {
  const w = word.replace(/ · failsafe$/, '');
  if (w.length <= 16) return w;
  if (/battery critical/i.test(w)) return 'Battery critical';
  if (/motor/i.test(w)) return 'Motor failure';
  if (/gps|gnss/i.test(w)) return 'GPS lost';
  return 'Critical';
}

function gpsQuality(d: Drone) {
  if (d.gps_age_s != null && d.gps_age_s > 2) return `no data for ${num(d.gps_age_s, 0)} s`;
  const fix = d.gps_fix != null && d.gps_fix >= 3 ? '3D fix' : d.gps_fix ? `${d.gps_fix}D fix` : 'no fix';
  return `${fix} · ${d.gps_sats ?? '–'} sats · ±${num(d.gps_eph_m, 1)} m`;
}

// `alert`: the newest alert about this drone. A critical one shows on the card in the same render
// as the banner and the timeline marker (they all come from the same alert list).
export default function TelemetryCard({ d, ageS, agent, env, heightMaxM, selected, onSelect, alert }: {
  d: Drone; ageS: number | null; agent?: PreviewDrone; env: EnvState | null; heightMaxM: number;
  selected: boolean; onSelect: () => void; alert?: Alert;
}) {
  const st0 = droneStatus(d, ageS);
  const st: typeof st0 = alert?.severity === 'critical' && st0.level !== 'critical'
    ? { ...st0, level: 'critical', word: alert.text.replace(/^Drone \d+: /, '') } : st0;
  const altFrac = Math.min(1, Math.max(0, (d.alt_m ?? 0) / heightMaxM));
  // display only: a drone on the ground reads 0 m, not the estimator's -1 m (AGL noise)
  const altShown = d.alt_m != null && d.alt_m < 0 && d.alt_m > -5 ? 0 : d.alt_m;
  const hl = health(d);
  const fails = activeFailures(env, d.id);
  // Health names the active failure: PX4's flags, the critical battery, PX4's failsafe landing
  // (from the alert when the flag is not in the telemetry), then what was injected
  const batCrit = d.battery_pct != null && d.battery_pct < 15;
  const pxLanding = !d.failsafe && alert?.severity === 'critical' && /PX4/.test(alert.text);
  const crit = [...(batCrit ? ['battery critical'] : []), ...hl.map((h) => `PX4: ${h}`), ...(pxLanding ? ['PX4: failsafe landing'] : [])];
  return (
    <article className={`card${selected ? ' selected' : ''}`} style={{ opacity: staleOpacity(ageS) }} aria-label={`Drone ${d.id}`}
      data-status={st.level} data-essential>
      <header className="card-head">
        <button className="chip" style={{ background: droneColor(d.id), color: droneInk(d.id) }} onClick={onSelect}
          aria-label={`Select drone ${d.id} (key ${d.id})`} aria-pressed={selected} tabIndex={-1}>{d.id}</button>
        <span className="card-title">Drone {d.id}</span>
        <span className="role" title={activity(d, agent)}>{activity(d, agent)}</span>
        <span className={`status status-${st.level}`} role="status" title={st.word} aria-label={st.word}>
          <span aria-hidden="true">{ICON[st.level]}</span> {pill(st.word)}
        </span>
      </header>
      <div className="card-body">
        <div className="alt-gauge" aria-hidden="true">
          <span style={{ height: `${altFrac * 100}%`, background: heightColor(d.alt_m, heightMaxM) }} />
        </div>
        <div className="figures">
          <div className="fig"><span className="label">Altitude</span><span className="value">{num(altShown, 0)}<small> m</small></span></div>
          <div className="fig"><span className="label">Speed</span><span className="value">{num(d.speed_ms, 1)}<small> m/s</small></span></div>
          <div className="fig"><span className="label">Battery{d.battery_src === 'model' ? <span className="detail"> (model)</span> : ''}</span><span className="value">{num(d.battery_pct, 0)}<small> %</small></span></div>
        </div>
        <dl className="rows">
          {/* airborne: armed goes without saying, so the line shows how far the drone leans instead
              (wind; the signature demo's beat 5); on the ground: armed or not */}
          <dt>Mode</dt><dd>{d.mode ?? '–'} · {d.armed && (d.alt_m ?? 0) > 3 && d.roll_deg != null && d.pitch_deg != null
            ? `tilt ${Math.round(Math.hypot(d.roll_deg, d.pitch_deg))}°` : d.armed ? 'armed' : 'disarmed'}</dd>
          <dt>GPS</dt><dd>{gpsQuality(d)}</dd>
          <dt className="opt">Attitude</dt><dd className="opt">roll {num(d.roll_deg, 0)}° · pitch {num(d.pitch_deg, 0)}° · yaw {num(d.yaw_deg, 0)}°</dd>
          <dt>Health</dt>
          <dd className={crit.length ? 'status-critical' : fails.length ? 'status-caution' : ''}>
            {crit.length || fails.length ? [...crit, ...fails.map((f) => `injected: ${f}`)].join(' · ') : 'no faults, no failures injected'}
          </dd>
        </dl>
      </div>
    </article>
  );
}
