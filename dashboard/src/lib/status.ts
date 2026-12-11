// One drone's status line, from what PX4 itself reports (not from what was injected), plus the
// autonomy state from the ground station. Used by the cards, the alerts and the checklist.
import type { Drone, EnvState, PreviewDrone } from './telemetry';

export type Level = 'ok' | 'caution' | 'critical';
export type Status = { level: Level; word: string };
export const ICON: Record<Level, string> = { ok: '✓', caution: '▲', critical: '■' };

export function droneStatus(d: Drone, ageS: number | null): Status {
  if (ageS == null || ageS > 5) return { level: 'critical', word: 'No data' };
  const gpsLost = d.gnss_lost || (d.gps_age_s != null && d.gps_age_s > 2);
  if (d.motor_failure) return { level: 'critical', word: 'Motor failure' };
  if (gpsLost) return { level: 'critical', word: d.failsafe ? 'GPS lost · failsafe' : 'GPS lost' };
  // battery before the generic failsafe: a critical battery is what makes PX4's failsafe land it
  const batCrit = d.battery_pct != null && d.battery_pct < 15;
  if (batCrit) return { level: 'critical', word: d.failsafe ? 'Battery critical · failsafe' : 'Battery critical' };
  if (d.failsafe) return { level: 'critical', word: 'Failsafe' };
  if (ageS > 1.5) return { level: 'caution', word: `Stale ${ageS.toFixed(0)} s` };
  if (d.battery_pct != null && d.battery_pct < 30) return { level: 'caution', word: 'Battery low' };
  if (d.gps_fix != null && d.gps_fix < 3) return { level: 'caution', word: 'Weak GPS' };
  return { level: 'ok', word: 'OK' };
}

// Health line: PX4's own flags, short words, '' when all fine.
export function health(d: Drone): string[] {
  const out: string[] = [];
  if (d.failsafe) out.push('failsafe');
  if (d.pos_invalid) out.push('no position');
  if (d.gnss_lost) out.push('GNSS lost');
  if (d.motor_failure) out.push('motor');
  return out;
}

// Active (injected) failures in effect for this drone, from /swarm/env_state.
export function activeFailures(env: EnvState | null, id: number): string[] {
  const s = env?.drones?.[`drone_${id}`];
  if (!s) return [];
  const out: string[] = [];
  if (s.gps && s.gps !== 'ok') out.push(`GPS ${s.gps}`);
  if (s.motor_off != null) out.push(`motor ${s.motor_off + 1} off`);
  if (s.comms === 'down') out.push('radio down');
  for (const k of ['imu', 'baro', 'mag'] as const) { const v = s[k]; if (v && v !== 'ok') out.push(`${k === 'imu' ? 'IMU' : k} ${v}`); }
  const th = Object.entries(s.thrust ?? {}); if (th.length) out.push(`thrust ${th.map(([m, f]) => `m${Number(m) + 1} ${Math.round(Number(f) * 100)} %`).join(', ')}`);
  if (s.camera && s.camera !== 'ok') out.push(`camera ${s.camera}`);
  if (s.lidar && s.lidar !== 'ok') out.push(`LiDAR ${s.lidar}`);
  return out;
}

// What the drone is doing, in words: autonomy state when known, PX4's otherwise. A drone that
// failed and sits on the ground reads "down", not "armed" (PX4 may still report armed).
const AGENT_WORD: Record<string, string> = {
  standby: 'waiting for a mission', boot: 'starting', arming: 'arming', climb: 'taking off', transit: 'to next lane',
  survey: 'surveying', formation: 'in formation', return: 'returning', rtl: 'returning (battery)',
  landing: 'landing', landed: 'landed', failed: 'failed', paused: 'paused',
};
export function activity(d: Drone, a: PreviewDrone | undefined): string {
  const onGround = d.alt_m != null && d.alt_m < 1;
  if (a?.st === 'failed') return onGround ? 'failed · down' : 'failed · PX4 failsafe in control';
  if (a?.st) return AGENT_WORD[a.st] ?? a.st;
  return d.armed ? 'armed' : 'on the ground';
}
