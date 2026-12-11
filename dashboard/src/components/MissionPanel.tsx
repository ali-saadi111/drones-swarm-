'use client';
// Mission panel (N): draw a survey area or formation waypoints on the map, pick the drones, start;
// then pause / resume / abort. Sends JSON on /gcs/mission_cmd; the ground station merges it over
// the mission template and relays it to each drone's /drone_k/autonomy/command. Start works only
// when the drones are waiting in standby (tools/phase6_demo.sh), and says so otherwise.
import { useState } from 'react';
import type { MapPreview, OutTopic } from '@/lib/telemetry';
import type { EditMode } from './MapView';

type Kind = 'area' | 'waypoints';

export default function MissionPanel({ preview, n, publish, edit, setEdit, onClose }: {
  preview: MapPreview | null; n: number; publish: (t: OutTopic, o: unknown) => boolean;
  edit: EditMode; setEdit: (e: EditMode) => void; onClose: () => void;
}) {
  const [kind, setKind] = useState<Kind>('area');
  const [points, setPoints] = useState<[number, number][]>([]);
  const [alt, setAlt] = useState(50);
  const [drones, setDrones] = useState<number[]>(Array.from({ length: n }, (_, i) => i + 1));
  const [result, setResult] = useState<string>('');
  const [confirmAbort, setConfirmAbort] = useState(false);
  const ms = preview?.mission;
  const state = ms?.state ?? null;
  const drawing = edit != null;

  const startDraw = () => {
    setPoints([]);
    const pts: [number, number][] = [];
    // one array for the whole drawing; a third click on an area starts it again
    const editPoint = (q: [number, number]) => {
      if (kind === 'area' && pts.length >= 2) pts.length = 0;
      pts.push(q);
      setPoints([...pts]);
      setEdit({ kind, points: [...pts], onPoint: editPoint });
    };
    setEdit({ kind, points: pts, onPoint: editPoint });
  };

  const area = kind === 'area' && points.length === 2 ? (() => {
    const [[e1, n1], [e2, n2]] = points;
    return { center: [(e1 + e2) / 2, (n1 + n2) / 2], size: [Math.abs(n2 - n1), Math.abs(e2 - e1)], heading_deg: 0 };
  })() : null;
  const areaOk = area != null && area.size[0] >= 40 && area.size[1] >= 40 && area.size[0] <= 600 && area.size[1] <= 600;
  const wpOk = kind === 'waypoints' && points.length >= 2;
  const canStart = state === 'standby' && drones.length > 0 && (kind === 'area' ? areaOk : wpOk);
  const why = !preview ? 'No ground station: start the simulator with the autonomy (tools/phase6_demo.sh).'
    : state !== 'standby' ? `A mission is ${state ?? 'running'}: Start needs the drones waiting on the ground (restart the sim in standby).`
    : kind === 'area' && !area ? 'Draw the area: two opposite corners on the map.'
    : kind === 'area' && !areaOk ? 'Area sides must be 40–600 m.'
    : kind === 'waypoints' && !wpOk ? 'Add at least two waypoints on the map.'
    : !drones.length ? 'Pick at least one drone.' : '';

  const send = (o: object, text: string) => setResult(publish('/gcs/mission_cmd', o) ? `✓ Sent: ${text}` : '■ Not sent: no connection');
  const start = () => {
    const mission = kind === 'area'
      ? { type: 'survey', altitude_m: alt, area }
      : { type: 'formation', altitude_m: alt, formation: { waypoints: points.map(([e, nn]) => [Math.round(e), Math.round(nn)]) } };
    send({ cmd: 'start', mission, drones }, `start ${mission.type} with drones ${drones.join(', ')}`);
    setEdit(null);
  };

  return (
    <aside className="overlay mission" aria-label="Mission panel" data-essential>
      <header className="overlay-head">
        <h2>Mission</h2>
        <span className="muted">Ground station: {state ?? 'not connected'}{ms?.name ? ` · ${ms.name}` : ''}</span>
        <button className="btn" onClick={() => { setEdit(null); onClose(); }}>Close (N)</button>
      </header>
      <div className="mission-row" role="radiogroup" aria-label="Mission type">
        <span className="label">Type</span>
        {(['area', 'waypoints'] as Kind[]).map((k) => (
          <button key={k} role="radio" aria-checked={kind === k} className={`btn chip-btn${kind === k ? ' on' : ''}`}
            onClick={() => { setKind(k); setPoints([]); setEdit(null); }}>{k === 'area' ? 'Survey area' : 'Formation waypoints'}</button>
        ))}
      </div>
      <div className="mission-row">
        <button className={`btn${drawing ? ' on' : ''}`} onClick={() => (drawing ? setEdit(null) : startDraw())} aria-pressed={drawing}>
          {drawing ? 'Done drawing' : kind === 'area' ? 'Draw area on the map' : 'Add waypoints on the map'}
        </button>
        <button className="btn" onClick={() => { setPoints([]); if (drawing) startDraw(); }} disabled={!points.length}>Clear</button>
        <span className="muted">
          {area ? `${area.size[1].toFixed(0)} m × ${area.size[0].toFixed(0)} m, lanes north–south` : kind === 'waypoints' ? `${points.length} waypoints` : 'nothing drawn'}
        </span>
      </div>
      <div className="mission-row">
        <label className="label" htmlFor="m-alt">Height above take-off</label>
        <input id="m-alt" className="input" type="number" min={20} max={120} step={5} value={alt}
          onChange={(e) => setAlt(Math.min(120, Math.max(20, parseInt(e.target.value || '50', 10))))} />
        <span className="muted">m</span>
      </div>
      <div className="mission-row" role="group" aria-label="Drones">
        <span className="label">Drones</span>
        {Array.from({ length: n }, (_, i) => i + 1).map((k) => (
          <button key={k} className={`btn chip-btn${drones.includes(k) ? ' on' : ''}`} aria-pressed={drones.includes(k)}
            onClick={() => setDrones((d) => (d.includes(k) ? d.filter((x) => x !== k) : [...d, k].sort()))}>{k}</button>
        ))}
      </div>
      <div className="mission-row">
        <button className="btn primary" disabled={!canStart} onClick={start}>Assign and start</button>
        <button className="btn" disabled={state !== 'running'} onClick={() => send({ cmd: 'pause' }, 'pause (drones hold position)')}>Pause</button>
        <button className="btn" disabled={state !== 'paused'} onClick={() => send({ cmd: 'resume' }, 'resume')}>Resume</button>
        {!confirmAbort ? (
          <button className="btn danger" disabled={state !== 'running' && state !== 'paused'} onClick={() => setConfirmAbort(true)}>Abort…</button>
        ) : (
          <button className="btn danger" onClick={() => { send({ cmd: 'abort' }, 'abort (drones return and land)'); setConfirmAbort(false); }}>
            Confirm abort: all return and land
          </button>
        )}
      </div>
      <p className="scenario-result" role="status">{result || why || 'Ready.'}</p>
    </aside>
  );
}
