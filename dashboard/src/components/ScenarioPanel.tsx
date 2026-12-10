'use client';
// Phase 4 scenario panel: live calls to /swarm/inject (the same service scenario files use).
// Opens over the map with S; every button says what it does and the answer is shown below.
import { useState } from 'react';
import type { EnvEvent, EnvState, InjectResult } from '@/lib/telemetry';

type Btn = { label: string; action: string; args?: string; world?: boolean };

const GROUPS: { title: string; buttons: Btn[] }[] = [
  {
    title: 'Weather (whole world)',
    buttons: [
      { label: 'Calm', action: 'calm', world: true },
      { label: 'Breeze 4 m/s', action: 'wind', args: 'speed=4 dir=250 turb=light gust_rate=0', world: true },
      { label: 'Strong 9 m/s, gusts', action: 'wind', args: 'speed=9 dir=250 turb=moderate gust_rate=3 gust_amp=5', world: true },
      { label: 'Rain', action: 'rain', args: 'intensity=0.7', world: true },
      { label: 'Fog 80 m', action: 'fog', args: 'visibility=80', world: true },
      { label: 'Dusk', action: 'light', args: 'level=0.15', world: true },
      { label: 'Clear sky', action: 'clear', world: true },
    ],
  },
  {
    title: 'Failures (selected drones)',
    buttons: [
      { label: 'GPS lost', action: 'gps_loss' },
      { label: 'GPS jump 50 m', action: 'gps_jump', args: 'm=50' },
      { label: 'GPS back', action: 'gps_restore' },
      { label: 'Motor 1 off', action: 'motor_off', args: 'motor=1' },
      { label: 'Motor 1 at 60 %', action: 'thrust', args: 'motor=1 scale=0.6' },
      { label: 'Motors normal', action: 'motor_restore' },
      { label: 'Camera drop', action: 'camera_drop' },
      { label: 'Camera back', action: 'camera_restore' },
      { label: 'Battery to 20 %', action: 'battery', args: 'soc=0.2' },
    ],
  },
  {
    title: 'Radio (selected drones)',
    buttons: [
      { label: 'Radio down', action: 'comms_down' },
      { label: 'Radio up', action: 'comms_up' },
    ],
  },
];

export default function ScenarioPanel({ n, canInject, inject, events, env, onClose }: {
  n: number; canInject: boolean; inject: (t: string, a: string, args?: string) => Promise<InjectResult>;
  events: EnvEvent[]; env: EnvState | null; onClose: () => void;
}) {
  const [target, setTarget] = useState('drone_3');
  const [busy, setBusy] = useState(false);
  const [last, setLast] = useState<InjectResult | null>(null);

  const run = async (b: Btn) => {
    setBusy(true);
    const r = await inject(b.world ? 'world' : target, b.action, b.args ?? '');
    setLast(r);
    setBusy(false);
  };
  const targets = ['all', ...Array.from({ length: n }, (_, i) => `drone_${i + 1}`)];
  const w = env?.wind;

  return (
    <aside className="scenario" aria-label="Scenario panel">
      <header className="scenario-head">
        <h2>Scenario</h2>
        <span className="scenario-env">
          {w ? `Wind ${w.speed.toFixed(0)} m/s from ${w.dir.toFixed(0)}°, ${w.turb} turbulence` : 'No environment state yet'}
        </span>
        <button className="btn" onClick={onClose} aria-label="Close scenario panel (S)">Close</button>
      </header>
      {!canInject && <p className="scenario-note">Environment not running: start with tools/swarm.sh --env</p>}
      <div className="scenario-targets" role="radiogroup" aria-label="Target">
        <span className="label">Target</span>
        {targets.map((t) => (
          <button key={t} role="radio" aria-checked={target === t} className={`btn chip-btn${target === t ? ' on' : ''}`}
            onClick={() => setTarget(t)}>{t === 'all' ? 'All' : t.replace('drone_', '')}</button>
        ))}
      </div>
      {GROUPS.map((g) => (
        <section key={g.title} className="scenario-group">
          <h3>{g.title}</h3>
          <div className="scenario-buttons">
            {g.buttons.map((b) => (
              <button key={b.label} className="btn" disabled={!canInject || busy} onClick={() => run(b)}>{b.label}</button>
            ))}
          </div>
        </section>
      ))}
      <p className="scenario-result" role="status">
        {last ? `${last.ok ? '✓' : '■'} ${last.message}` : 'Pick a target, then an action.'}
      </p>
      <ol className="scenario-log" aria-label="Recent events">
        {events.slice(-5).reverse().map((e, i) => (
          <li key={`${e.t_sim}-${i}`}>
            <span className="t">{e.t_sim.toFixed(0)} s</span> {e.target} · {e.action.replace(/_/g, ' ')}
            {e.ok ? '' : ' (failed)'}
          </li>
        ))}
      </ol>
    </aside>
  );
}
