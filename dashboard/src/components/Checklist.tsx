'use client';
// Pre-flight checklist (C): every line is a real check on live data, run one after another when the
// screen opens (or on "Run again"). A line that has not run says so and shows no result; nothing
// moves before it has run. Failures say which drones and why.
import { useCallback, useEffect, useRef, useState } from 'react';
import type { Swarm } from '@/lib/telemetry';

type Result = { r: 'pass' | 'warn' | 'fail'; detail: string };
type Check = { label: string; run: (s: Swarm, now: number) => Result };

const ids = (xs: { id: number }[]) => xs.map((d) => d.id).join(', ');
const ageOf = (s: Swarm, a: number | null, now: number) => (a == null || !s.frame ? null : a + (now - s.frame.receivedAt) / 1000);

export const CHECKS: Check[] = [
  { label: 'Connection to the simulator', run: (s) => (s.link === 'live' ? { r: 'pass', detail: 'WebSocket bridge connected' } : { r: 'fail', detail: `bridge ${s.link}` }) },
  { label: 'Telemetry from every drone', run: (s, now) => {
    const ds = s.frame?.drones ?? [];
    if (!ds.length) return { r: 'fail', detail: 'no telemetry received' };
    const stale = ds.filter((d) => { const a = ageOf(s, d.age_s, now); return a == null || a > 1.5; });
    return stale.length ? { r: 'fail', detail: `stale: drone ${ids(stale)}` } : { r: 'pass', detail: `${ds.length} of ${ds.length} fresh (< 1.5 s)` };
  } },
  { label: 'GPS: 3D fix, ≥ 6 satellites, error ≤ 2.5 m', run: (s) => {
    const ds = s.frame?.drones ?? [];
    if (!ds.length) return { r: 'fail', detail: 'no telemetry' };
    const bad = ds.filter((d) => (d.gps_fix ?? 0) < 3 || (d.gps_sats ?? 0) < 6 || (d.gps_eph_m ?? 99) > 2.5 || d.gnss_lost);
    return bad.length ? { r: 'fail', detail: `drone ${ids(bad)}: ${bad.map((d) => `${d.gps_sats ?? 0} sats ±${(d.gps_eph_m ?? 0).toFixed(1)} m`).join('; ')}` }
      : { r: 'pass', detail: `all ${ds.length}: ${Math.min(...ds.map((d) => d.gps_sats ?? 0))}+ satellites` };
  } },
  { label: 'Position estimate valid', run: (s) => {
    const ds = s.frame?.drones ?? [];
    const bad = ds.filter((d) => d.pos_invalid || d.lat == null);
    return !ds.length ? { r: 'fail', detail: 'no telemetry' } : bad.length ? { r: 'fail', detail: `no valid position: drone ${ids(bad)}` } : { r: 'pass', detail: 'PX4 estimator reports a position on every drone' };
  } },
  { label: 'Batteries ≥ 50 %', run: (s) => {
    const ds = s.frame?.drones ?? [];
    if (!ds.length) return { r: 'fail', detail: 'no telemetry' };
    const low = ds.filter((d) => (d.battery_pct ?? 0) < 30), mid = ds.filter((d) => (d.battery_pct ?? 0) < 50);
    const min = Math.min(...ds.map((d) => d.battery_pct ?? 0));
    return low.length ? { r: 'fail', detail: `below 30 %: drone ${ids(low)}` } : mid.length ? { r: 'warn', detail: `below 50 %: drone ${ids(mid)}` } : { r: 'pass', detail: `lowest ${min.toFixed(0)} %` };
  } },
  { label: 'PX4 health: no failsafe, motors normal', run: (s) => {
    const ds = s.frame?.drones ?? [];
    const bad = ds.filter((d) => d.failsafe || d.motor_failure);
    return !ds.length ? { r: 'fail', detail: 'no telemetry' } : bad.length ? { r: 'fail', detail: `drone ${ids(bad)}` } : { r: 'pass', detail: 'no failsafe flags' };
  } },
  { label: 'Ground station reporting', run: (s, now) => {
    if (!s.preview) return { r: 'fail', detail: 'no map preview received (ground station not running?)' };
    const age = (now - s.preview.at) / 1000;
    return age > 5 ? { r: 'fail', detail: `last report ${age.toFixed(0)} s ago` } : { r: 'pass', detail: `mission "${s.preview.m.mission?.name ?? '?'}", ${s.preview.m.mission?.state ?? '?'}` };
  } },
  { label: 'Autonomy running on every drone', run: (s) => {
    const n = s.frame?.drones.length ?? 0;
    const st = s.preview?.m.drones ?? {};
    const have = Object.keys(st).length;
    if (!n) return { r: 'fail', detail: 'no telemetry' };
    return have < n ? { r: 'fail', detail: `${have} of ${n} agents report` } : { r: 'pass', detail: `${have} agents: ${[...new Set(Object.values(st).map((d) => d.st))].join(', ')}` };
  } },
  { label: 'Environment running, wind within limits', run: (s) => {
    const w = s.env?.wind;
    if (!w) return { r: 'fail', detail: 'no environment state (tools/swarm.sh --env)' };
    const d = `wind ${w.speed.toFixed(1)} m/s from ${w.dir.toFixed(0)}°`;
    return w.speed > 12 ? { r: 'fail', detail: `${d} (> 12 m/s)` } : w.speed > 8 ? { r: 'warn', detail: `${d} (> 8 m/s)` } : { r: 'pass', detail: d };
  } },
  { label: 'Camera from every drone', run: (s, now) => {
    const n = s.frame?.drones.map((d) => d.id) ?? [];
    if (!n.length) return { r: 'fail', detail: 'no telemetry' };
    const missing = n.filter((k) => { const c = s.cameras.current.get(k); return !c || now - c.rx > 5000; });
    return missing.length ? { r: 'fail', detail: `no recent frame: drone ${missing.join(', ')}` } : { r: 'pass', detail: `${n.length} cameras sending` };
  } },
  { label: 'Simulation running (not paused)', run: (s) => (!s.sim ? { r: 'warn', detail: 'pause control not running' } : s.sim.paused ? { r: 'fail', detail: 'paused: press Space' } : { r: 'pass', detail: `world ${s.sim.world ?? ''}` }) },
];

const ICON = { pass: '✓', warn: '▲', fail: '✗' } as const;
const CLS = { pass: 'ok', warn: 'caution', fail: 'critical' } as const;

// auto (the signature demo, ?demo=1): runs again every 3 s until every check passes, then calls
// onAllPassed (the demo starts the mission) and closes itself after AUTO_CLOSE_S, so the audience
// sees "all passed" before the take-off.
const AUTO_RETRY_MS = 3000, AUTO_CLOSE_S = 6;

export default function Checklist({ swarm, onClose, auto = false, onAllPassed }:
  { swarm: Swarm; onClose: () => void; auto?: boolean; onAllPassed?: () => void }) {
  const [results, setResults] = useState<(Result | null)[]>(CHECKS.map(() => null));
  const [running, setRunning] = useState<number | null>(null);
  const live = useRef(swarm);
  // the page re-renders with every telemetry frame and passes new callbacks each time; keep the
  // latest in refs so the auto timers below are not reset by every render
  const cb = useRef({ onClose, onAllPassed });
  useEffect(() => { live.current = swarm; cb.current = { onClose, onAllPassed }; });
  const passedOnce = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const run = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    setResults(CHECKS.map(() => null));
    const step = (i: number) => {
      if (i >= CHECKS.length) { setRunning(null); return; }
      setRunning(i);
      timer.current = setTimeout(() => {
        const r = CHECKS[i].run(live.current, performance.now());
        setResults((rs) => rs.map((x, j) => (j === i ? r : x)));
        step(i + 1);
      }, 250);
    };
    step(0);
  }, []);
  useEffect(() => {
    const t = setTimeout(run, 0);
    return () => { clearTimeout(t); if (timer.current) clearTimeout(timer.current); };
  }, [run]);

  const done = results.filter(Boolean) as Result[];
  const fails = done.filter((r) => r.r === 'fail').length, warns = done.filter((r) => r.r === 'warn').length;
  const finished = running == null && done.length === CHECKS.length;
  useEffect(() => {
    if (!auto || !finished) return;
    if (!fails && !passedOnce.current) { passedOnce.current = true; cb.current.onAllPassed?.(); }
    const t = setTimeout(fails ? run : () => cb.current.onClose(), fails ? AUTO_RETRY_MS : AUTO_CLOSE_S * 1000);
    return () => clearTimeout(t);
  }, [auto, finished, fails, run]);
  return (
    <aside className="overlay checklist" aria-label="Pre-flight checklist" data-essential>
      <header className="overlay-head">
        <h2>Pre-flight checklist</h2>
        <button className="btn" onClick={run} disabled={running != null}>Run again</button>
        <button className="btn" onClick={onClose}>Close (C)</button>
      </header>
      <ol className="checks">
        {CHECKS.map((c, i) => {
          const r = results[i];
          return (
            <li key={c.label} className="check" data-result={r?.r ?? (running === i ? 'running' : 'not-run')}>
              <span className={`check-icon ${r ? `status-${CLS[r.r]}` : 'muted'}`} aria-hidden="true">{r ? ICON[r.r] : '○'}</span>
              <span className="check-label">{c.label}</span>
              <span className={`check-detail ${r ? `status-${CLS[r.r]}` : 'muted'}`}>
                {r ? r.detail : running === i ? 'Checking…' : 'Not checked yet'}
              </span>
            </li>
          );
        })}
      </ol>
      <p className={`check-summary ${running != null ? 'muted' : fails ? 'status-critical' : warns ? 'status-caution' : 'status-ok'}`} role="status">
        {running != null ? `Checking ${running + 1} of ${CHECKS.length}…`
          : fails ? `■ ${fails} failed, ${warns} warnings: not ready to fly` : warns ? `▲ All passed, ${warns} warnings` : `✓ All ${CHECKS.length} checks passed`}
      </p>
    </aside>
  );
}
