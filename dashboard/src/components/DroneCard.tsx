'use client';
// One drone as a card: black-and-white render of the drone on a gradient, its name, what it is
// doing as a small uppercase label, then height / speed / battery. The status (from PX4's own
// flags, lib/status) shows as a pill; a critical one turns the card's edge and label red.
import type { Alert, Drone, PreviewDrone } from '@/lib/telemetry';
import { droneColor, staleOpacity } from '@/lib/design';
import { activity, droneStatus, ICON } from '@/lib/status';
import DroneIcon from './DroneIcon';

export function num(v: number | null | undefined, digits: number) {
  if (v == null || !Number.isFinite(v)) return '–';
  const s = v.toFixed(digits);
  return /^-0(\.0+)?$/.test(s) ? s.slice(1) : s;
}

export default function DroneCard({ d, ageS, agent, selected, onSelect, alert, alt }: {
  d: Drone; ageS: number | null; agent?: PreviewDrone; selected: boolean; onSelect: () => void; alert?: Alert; alt: boolean;
}) {
  const st0 = droneStatus(d, ageS);
  const st = alert?.severity === 'critical' && st0.level !== 'critical'
    ? { ...st0, level: 'critical' as const, word: alert.text.replace(/^Drone \d+: /, '') } : st0;
  const onGround = d.alt_m != null && d.alt_m < 1;
  const doing = activity(d, agent).replace('PX4 failsafe in control', 'PX4 in control');
  const altV = onGround ? 0 : d.alt_m;             // landed drones read 0, not -1
  return (
    <button className={`dcard${alt ? ' alt' : ''}${selected ? ' selected' : ''}`} onClick={onSelect} data-status={st.level}
      aria-pressed={selected} aria-label={`Drone ${d.id}: ${activity(d, agent)}, ${st.word} (key ${d.id})`} tabIndex={-1}
      style={{ opacity: staleOpacity(ageS), ['--c' as string]: droneColor(d.id) }} data-essential>
      {/* eslint-disable-next-line @next/next/no-img-element -- small static render, no optimisation needed */}
      <img className="dcard-art" src={`/drones/drone_${((d.id - 1) % 6) + 1}.webp`} alt="" />
      <span className="dcard-top">
        <span className="dnum" style={{ color: droneColor(d.id) }}><DroneIcon /><b>{d.id}</b></span>
        <span className={`pill status-${st.level}`} role="status"><span aria-hidden="true">{ICON[st.level]}</span> {st.word.split(' · ')[0]}</span>
      </span>
      <span className="dcard-foot">
        <span className="dcard-name">Drone {d.id}</span>
        <span className="dcard-label label-up">{doing}</span>
        <span className="dcard-figs">
          <span>{num(altV, 0)}<small>m</small></span>
          <span>{num(d.speed_ms, 1)}<small>m/s</small></span>
          <span>{num(d.battery_pct, 0)}<small>%</small></span>
        </span>
        <span className="bar" style={{ width: `${Math.max(0, Math.min(100, d.battery_pct ?? 0))}%` }} aria-hidden="true" />
      </span>
    </button>
  );
}
