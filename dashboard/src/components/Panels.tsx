'use client';
// Smaller panels: event log, critical banner, mission timeline, help overlay, debrief card.
import type { Alert, MapPreview, ReplayState, Severity } from '@/lib/telemetry';

export const SEV_ICON: Record<Severity, string> = { critical: '■', warning: '▲', info: '●' };
const SEV_WORD: Record<Severity, string> = { critical: 'Critical', warning: 'Warning', info: 'Info' };
const SEV_CLS: Record<Severity, string> = { critical: 'critical', warning: 'caution', info: 'info' };

export function fmtT(t: number) {
  const s = Math.max(0, Math.round(t));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

export function EventLog({ alerts, max = 9 }: { alerts: Alert[]; max?: number }) {
  const shown = [...alerts].sort((a, b) => b.t - a.t || b.id - a.id).slice(0, max);
  return (
    <section className="eventlog" aria-label="Event log" data-essential>
      <h2 className="panel-title">Events <span className="muted">{alerts.length ? `${alerts.length} so far` : ''}</span></h2>
      {shown.length ? (
        <ol>
          {shown.map((a) => (
            <li key={a.id} className={`ev ev-${a.severity}`}>
              <span className={`ev-sev status-${SEV_CLS[a.severity]}`}><span aria-hidden="true">{SEV_ICON[a.severity]}</span> {SEV_WORD[a.severity]}</span>
              <span className="ev-t">{fmtT(a.t)}</span>
              <span className="ev-text">{a.text}</span>
            </li>
          ))}
        </ol>
      ) : <p className="empty-line">No events yet.</p>}
    </section>
  );
}

export function CriticalBanner({ alert, onAck }: { alert: Alert | null; onAck: () => void }) {
  if (!alert) return null;
  return (
    <div className="banner" role="alert" data-essential>
      <span className="banner-kicker">Critical</span>
      <span className="banner-icon" aria-hidden="true">■</span>
      <span className="banner-text">{alert.text}</span>
      <button className="btn banner-ack" onClick={onAck}>Acknowledge (Enter)</button>
    </div>
  );
}

// Mission timeline: event markers by severity along the mission time; in replay also a playhead
// that can be dragged (scrubbing) and play/pause.
export function Timeline({ alerts, simT, replay, onSeek, onToggle }: {
  alerts: Alert[]; simT: number | null; replay: ReplayState | null;
  onSeek: (pos: number) => void; onToggle: () => void;
}) {
  let marks: { x: number; sev: Severity; text: string; key: string }[] = [];
  let head = 0, left = '', right = '', span = 0;
  const tick = 60;                // one hairline per minute
  if (replay) {
    const dur = Math.max(1, replay.dur);
    marks = replay.marks.filter((m) => m.severity !== 'info').map((m, i) => ({ x: m.pos / dur, sev: m.severity, text: m.text, key: `r${i}` }));
    head = replay.pos / dur;
    span = dur;
    left = fmtT(replay.pos);
    right = fmtT(replay.dur);
  } else if (simT != null) {
    span = Math.max(60, simT);
    marks = alerts.filter((a) => a.severity !== 'info').map((a) => ({ x: a.t / span, sev: a.severity, text: a.text, key: `a${a.id}` }));
    head = simT / span;
    left = `Sim time ${fmtT(simT)}`;
    right = '';
  }
  return (
    <section className="timeline" aria-label="Mission timeline" data-essential>
      {replay && (
        <button className="btn tl-play" onClick={onToggle} aria-label={replay.playing ? 'Pause replay (Space)' : 'Play replay (Space)'}>
          {replay.playing ? '❚❚ Pause' : '▶ Play'}
        </button>
      )}
      <span className="tl-label">{replay ? `Replay ${left}` : left || 'Timeline: waiting for telemetry'}</span>
      <div className="tl-track">
        {span > 0 && <span className="tl-ticks" aria-hidden="true" style={{ ['--tick' as string]: `${Math.min(100, (tick / span) * 100)}%` }} />}
        {span > 0 && <span className="tl-fill" aria-hidden="true" style={{ width: `${Math.min(100, Math.max(0, head * 100))}%` }} />}
        {marks.map((m) => (
          <span key={m.key} className={`tl-mark tl-${m.sev}`} style={{ left: `${Math.min(100, Math.max(0, m.x * 100))}%` }} title={m.text}>
            {SEV_ICON[m.sev]}
          </span>
        ))}
        <span className="tl-head" style={{ left: `${Math.min(100, Math.max(0, head * 100))}%` }} />
        {replay && (
          <input className="tl-scrub" type="range" min={0} max={replay.dur} step={0.5} value={replay.pos}
            aria-label="Replay position" onChange={(e) => onSeek(parseFloat(e.target.value))} />
        )}
      </div>
      <span className="tl-label">{right}</span>
    </section>
  );
}

export const KEYS: [string, string][] = [
  ['1 – 9', 'select a drone (camera, map ring)'], ['F', 'follow the selected drone'], ['M', '2D map / 3D view'],
  ['Space', 'pause / resume (simulation, or replay)'], ['P', 'presenter mode (full screen)'], ['T', 'light / dark theme'],
  ['+ / −', 'text and marker size'], ['N', 'mission panel'], ['S', 'scenario panel'], ['C', 'pre-flight checklist'],
  ['D', 'debrief card'], ['Enter', 'acknowledge the critical banner'], ['?', 'this help'], ['Esc', 'close panels'],
];

export function Help({ onClose }: { onClose: () => void }) {
  return (
    <aside className="overlay help" aria-label="Keyboard shortcuts">
      <header className="overlay-head"><h2>Keyboard</h2><button className="btn" onClick={onClose}>Close (Esc)</button></header>
      <dl className="keys">
        {KEYS.map(([k, v]) => <div key={k}><dt><kbd>{k}</kbd></dt><dd>{v}</dd></div>)}
      </dl>
      <p className="muted">Shortcuts are ignored while typing in a field. Space never scrolls the page or presses a focused button.</p>
    </aside>
  );
}

export type DebriefData = { coverage: number | null; photos: number | null; missionS: number | null; back: string;
  closest: number | null; realloc: number; critical: number };

export function debriefData(mp: MapPreview | null, alerts: Alert[], startT: number | null /* first airborne */, simT: number | null, closest: number | null): DebriefData {
  const ds = Object.values(mp?.drones ?? {});
  return {
    coverage: mp?.coverage?.covered ?? null,
    photos: mp?.coverage?.photos ?? null,
    missionS: startT != null && simT != null ? simT - startT : null,
    back: ds.length ? `${ds.filter((d) => d.st === 'landed').length} of ${ds.length}` : '–',
    closest,
    realloc: alerts.filter((a) => a.text.startsWith('Lanes re-allocated')).length,
    critical: alerts.filter((a) => a.severity === 'critical').length,
  };
}

export function Debrief({ data, onClose }: { data: DebriefData; onClose: () => void }) {
  const figs: [string, string, string][] = [
    ['Coverage', data.coverage == null ? '–' : (data.coverage * 100).toFixed(1), '%'],
    ['Flight time', data.missionS == null ? '–' : fmtT(data.missionS), 'min'],
    ['Drones landed', data.back, ''],
    ['Closest pair', data.closest == null ? '–' : data.closest.toFixed(1), 'm'],
    ['Photos', data.photos == null ? '–' : String(data.photos), ''],
    ['Critical events', String(data.critical), data.realloc ? `· ${data.realloc} re-allocation${data.realloc > 1 ? 's' : ''}` : ''],
  ];
  return (
    <aside className="overlay debrief" aria-label="Mission debrief" data-essential>
      <header className="overlay-head"><h2>Mission debrief</h2><button className="btn" onClick={onClose}>Close (D)</button></header>
      <div className="debrief-grid">
        {figs.map(([l, v, u]) => (
          <div key={l} className="debrief-fig"><span className="label">{l}</span><span className="key-figure">{v}<small> {u}</small></span></div>
        ))}
      </div>
      <p className="muted">Closest pair from telemetry positions at 4 Hz (the truth-based figure is in the run report).</p>
    </aside>
  );
}
