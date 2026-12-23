'use client';
// The dashboard: map (or 3D view, M) on the left; telemetry cards, camera and event log on the
// right; the mission timeline along the bottom. Overlays: scenario (S), mission (N), checklist (C),
// debrief (D), help (?). Presenter mode (P) is the same screen, full screen, with larger minimum
// text and fewer details. Space pauses the simulation (Gazebo; PX4 lockstep holds, D-037) or the
// replay.
import dynamic from 'next/dynamic';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import TelemetryCard from '@/components/TelemetryCard';
import ScenarioPanel from '@/components/ScenarioPanel';
import MissionPanel from '@/components/MissionPanel';
import Checklist from '@/components/Checklist';
import CameraFeed from '@/components/CameraFeed';
import { CriticalBanner, Debrief, debriefData, EventLog, fmtT, Help, Timeline } from '@/components/Panels';
import type { EditMode } from '@/components/MapView';
import { toEnu, useTelemetry, type Link } from '@/lib/telemetry';
import type { Alert } from '@/lib/telemetry';
import { heightMax } from '@/lib/design';

const MapView = dynamic(() => import('@/components/MapView'), { ssr: false });
const Scene3D = dynamic(() => import('@/components/Scene3D'), { ssr: false });

const SCALE_MIN = 0.7, SCALE_MAX = 1.6, SCALE_STEP = 0.1;
const BANNER_S = 12;            // critical banner: until acknowledged, at most this long (>= 8 s)
const LINK_TEXT: Record<Link, { icon: string; word: string; cls: string }> = {
  live: { icon: '●', word: 'Live', cls: 'ok' },
  connecting: { icon: '◌', word: 'Connecting', cls: 'caution' },
  offline: { icon: '■', word: 'Offline, retrying', cls: 'critical' },
};
type Overlay = null | 'scenario' | 'mission' | 'checklist' | 'debrief' | 'help';

function isTyping(t: EventTarget | null) {
  if (!(t instanceof HTMLElement)) return false;
  if (t.isContentEditable || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT') return true;
  return t instanceof HTMLInputElement && !['checkbox', 'radio', 'range', 'button', 'submit'].includes(t.type);
}

export default function Page() {
  const swarm = useTelemetry(4);
  const { frame, link, tracks, trails, latest, events, env, canInject, inject, mapPreview, preview, cameras, camTopics,
    camTick, sim, replay, alerts, publish, startT } = swarm;
  const [overlay, setOverlay] = useState<Overlay>(null);
  const [theme, setTheme] = useState<'dark' | 'light'>(() => (typeof document !== 'undefined' && document.documentElement.dataset.theme === 'light' ? 'light' : 'dark'));
  const [scale, setScale] = useState(() => (typeof document !== 'undefined' ? parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--scale')) || 1 : 1));
  const [presenter, setPresenter] = useState(false);
  const [view, setView] = useState<'2d' | '3d'>('2d');
  const [selected, setSelected] = useState(1);
  const [follow, setFollow] = useState(false);
  const [edit, setEdit] = useState<EditMode>(null);
  const [ackId, setAckId] = useState(0);
  const [now, setNow] = useState(0);
  const [note, setNote] = useState<string | null>(null);
  const closest = useRef<{ start: number | null; d: number | null; airborne: number | null }>({ start: null, d: null, airborne: null });
  const [airborneT, setAirborneT] = useState<number | null>(null);
  const [closestD, setClosestD] = useState<number | null>(null);
  const debriefAuto = useRef<number | null>(null);
  const [demo, setDemo] = useState(false);

  // ?presenter=1 starts in presenter mode (full screen still needs a key press: browsers allow it
  // only after a user gesture); ?demo=1 (./demo.sh) = presenter + the checklist running on its own
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const isDemo = q.get('demo') === '1';
    const t = setTimeout(() => {           // after the first render, so server and client HTML match
      if (isDemo || q.get('presenter') === '1') {
        document.documentElement.toggleAttribute('data-presenter', true);
        setPresenter(true);
      }
      if (isDemo) { setDemo(true); setOverlay('checklist'); }
    }, 0);
    return () => clearTimeout(t);
  }, []);

  const applyScale = useCallback((s: number) => {
    const v = Math.round(Math.min(SCALE_MAX, Math.max(SCALE_MIN, s)) * 10) / 10;
    document.documentElement.style.setProperty('--scale', String(v));
    localStorage.setItem('dash.scale', String(v));
    setScale(v);
  }, []);

  const drones = useMemo(() => frame?.drones ?? [], [frame]);
  const n = drones.length || Object.keys(preview?.m.drones ?? {}).length || 6;
  const paused = replay ? !replay.playing : !!sim?.paused;
  const simT = frame?.t ?? null;

  const togglePause = useCallback(() => {
    const ok = replay ? publish('/replay/control', { cmd: 'toggle' }) : sim ? publish('/swarm/sim_control', { cmd: 'toggle' }) : false;
    if (!ok) setNote(replay || sim ? 'Not connected' : 'Pause is not available (sim_control not running)');
  }, [replay, sim, publish]);

  // newest alert per drone (cards show a critical one at the same moment as the banner)
  const lastAlert = useMemo(() => {
    const m = new Map<number, Alert>();
    for (const a of alerts) if (a.k != null) m.set(a.k, a);
    return m;
  }, [alerts]);

  // only while it is as fresh as a banner would be; after that the card shows telemetry again
  const recentAlert = (k: number) => { const a = lastAlert.get(k); return a && now - a.wall < BANNER_S * 1000 ? a : undefined; };

  // critical banner: newest critical alert, not acknowledged, younger than BANNER_S
  const banner = useMemo(() => {
    const a = [...alerts].reverse().find((x) => x.severity === 'critical');
    return a && a.id > ackId && now - a.wall < BANNER_S * 1000 ? a : null;
  }, [alerts, ackId, now]);

  useEffect(() => {
    const onDown = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target)) return;
      const k = e.key;
      if (k === ' ' || e.code === 'Space') {
        e.preventDefault();                    // never scroll, never press the focused button
        if (!e.repeat) togglePause();
        return;
      }
      if (/^[1-9]$/.test(k)) { setSelected(parseInt(k, 10)); return; }
      switch (k.toLowerCase()) {
        case 't': {
          const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
          document.documentElement.dataset.theme = next;
          localStorage.setItem('dash.theme', next);
          setTheme(next);
          break;
        }
        case 'f': setFollow((f) => !f); break;
        case 'm': setView((v) => (v === '2d' ? '3d' : '2d')); break;
        case 'p': {
          setPresenter((p) => {
            const on = !p;
            document.documentElement.toggleAttribute('data-presenter', on);
            if (on) document.documentElement.requestFullscreen?.().catch(() => undefined);
            else if (document.fullscreenElement) document.exitFullscreen().catch(() => undefined);
            return on;
          });
          break;
        }
        case 's': setOverlay((o) => (o === 'scenario' ? null : 'scenario')); break;
        case 'n': setOverlay((o) => { if (o === 'mission') setEdit(null); return o === 'mission' ? null : 'mission'; }); break;
        case 'c': setOverlay((o) => (o === 'checklist' ? null : 'checklist')); break;
        case 'd': setOverlay((o) => (o === 'debrief' ? null : 'debrief')); break;
        case '?': case '/': setOverlay((o) => (o === 'help' ? null : 'help')); break;
        case 'escape': setOverlay(null); setEdit(null); break;
        case 'enter':
          if (e.target === document.body || e.target === document.documentElement) {
            const a = [...alerts].reverse().find((x) => x.severity === 'critical');
            if (a) setAckId(a.id);
          }
          break;
        case '+': case '=': applyScale(scale + SCALE_STEP); break;
        case '-': case '_': applyScale(scale - SCALE_STEP); break;
      }
    };
    const onUp = (e: KeyboardEvent) => {
      if ((e.key === ' ' || e.code === 'Space') && !isTyping(e.target)) e.preventDefault();   // buttons fire on keyup
    };
    window.addEventListener('keydown', onDown, true);
    window.addEventListener('keyup', onUp, true);
    return () => { window.removeEventListener('keydown', onDown, true); window.removeEventListener('keyup', onUp, true); };
  }, [scale, applyScale, togglePause, alerts]);

  // presenter: hide the cursor after 3 s without movement; leaving full screen leaves presenter mode
  useEffect(() => {
    if (!presenter) { document.body.classList.remove('cursor-hidden'); return; }
    let t: ReturnType<typeof setTimeout>;
    const move = () => {
      document.body.classList.remove('cursor-hidden');
      clearTimeout(t);
      t = setTimeout(() => document.body.classList.add('cursor-hidden'), 3000);
    };
    move();
    window.addEventListener('mousemove', move);
    return () => { clearTimeout(t); window.removeEventListener('mousemove', move); };
  }, [presenter]);

  useEffect(() => {
    const i = setInterval(() => setNow(performance.now()), 500);
    return () => clearInterval(i);
  }, []);
  useEffect(() => { if (note) { const t = setTimeout(() => setNote(null), 4000); return () => clearTimeout(t); } }, [note]);

  // closest pair from telemetry (both drones > 3 m up), for the debrief
  useEffect(() => {
    if (!frame) return;
    const c = closest.current;
    if (c.start !== startT) { c.start = startT; c.d = null; c.airborne = null; }
    if (c.airborne == null && frame.drones.some((d) => (d.alt_m ?? 0) > 3)) { c.airborne = frame.t; setAirborneT(frame.t); }
    const ref = preview?.m.reference;
    if (!ref) return;
    const ps = frame.drones.filter((d) => d.lat != null && d.amsl_m != null && (d.alt_m ?? 0) > 3)
      .map((d) => [...toEnu(ref, d.lat!, d.lon!), d.amsl_m!]);
    for (let i = 0; i < ps.length; i++)
      for (let j = i + 1; j < ps.length; j++) {
        const d = Math.hypot(ps[i][0] - ps[j][0], ps[i][1] - ps[j][1], ps[i][2] - ps[j][2]);
        if (c.d == null || d < c.d) c.d = d;
      }
    setClosestD(c.d);
  }, [frame, preview, startT]);

  // debrief opens by itself once, when every drone has landed or failed after a mission
  useEffect(() => {
    const ds = Object.values(preview?.m.drones ?? {});
    const over = ds.length > 0 && ds.every((d) => d.st === 'landed' || d.st === 'failed');
    const flew = airborneT != null && simT != null && simT - airborneT > 60 && closestD != null;
    if (over && flew && debriefAuto.current !== startT) {
      debriefAuto.current = startT;
      setOverlay('debrief');
    }
  }, [preview, startT, simT, closestD, airborneT]);

  // in a replay the link pill says Replay (with the bag and rate), not Live
  const lk = link === 'live' && replay
    ? { icon: '●', word: `Replay · ${replay.bag}${replay.rate !== 1 ? ` · ${replay.rate}×` : ''}`, cls: 'info' } : LINK_TEXT[link];
  const tNow = Math.max(now, frame?.receivedAt ?? 0);
  // while the sim or the replay is paused no data is expected: ages stay where they were
  const frozen = !!sim?.paused || (replay != null && !replay.playing);
  const ageOf = (a: number | null) => (a == null || !frame ? null : a + (frozen ? 0 : Math.max(0, tNow - frame.receivedAt) / 1000));
  // read-only test hooks for the Playwright checks (scripts/live_mission.mjs, verify.mjs)
  useEffect(() => {
    const w = window as unknown as Record<string, unknown>;
    w.__dashMission = preview?.m.mission ?? null;
    w.__dashArea = preview?.m.area ?? null;
    w.__dashAgents = Object.keys(preview?.m.drones ?? {}).sort((a, b) => Number(a) - Number(b)).map((k) => preview?.m.drones[k].st);
    w.__dashSim = sim;
    w.__dashSimT = simT;
    w.__dashReplay = replay;
  }, [preview, sim, simT, replay]);
  const hMax = heightMax(preview?.m.mission?.altitude_m, n, 8);
  const ms = preview?.m.mission;
  const cov = preview?.m.coverage?.covered;
  const airborne = drones.filter((d) => (d.alt_m ?? 0) > 3).length;

  return (
    <main className={`screen${presenter ? ' presenter' : ''}`}>
      <header className="topbar">
        <div className="brand">
          <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden="true">
            <path d="M16 2.5 27.7 9.25v13.5L16 29.5 4.3 22.75V9.25Z" fill="none" stroke="currentColor" strokeWidth="1.6" />
            {[[16, 8.5], [22.5, 12.25], [22.5, 19.75], [16, 23.5], [9.5, 19.75], [9.5, 12.25]].map(([x, y]) => (
              <circle key={`${x}-${y}`} cx={x} cy={y} r="1.9" fill="currentColor" />
            ))}
            <circle cx="16" cy="16" r="2.4" fill="none" stroke="currentColor" strokeWidth="1.4" />
          </svg>
          <div className="brand-text">
            <h1 className="title">swarmsim</h1>
            <span className="brand-sub">Ground station</span>
          </div>
        </div>
        <div className="readouts">
          <div className="readout">
            <span className="ro-label">Mission</span>
            <span className="meta" data-essential>
              {ms ? <>{ms.type === 'survey' ? 'Survey' : 'Formation'}<span className="meta-sub">{ms.state}</span></> : drones.length ? `${drones.length} drones` : 'No drones yet'}
            </span>
          </div>
          <div className="readout">
            <span className="ro-label">Sim time</span>
            <span className="key-figure sim-time" aria-label="Sim time" data-essential>{simT != null ? fmtT(simT) : '–:––'}</span>
          </div>
          {cov != null && (
            <div className="readout">
              <span className="ro-label">Coverage</span>
              <span className="key-figure coverage" aria-label="Coverage" data-essential>{(cov * 100).toFixed(0)}<small>%</small></span>
            </div>
          )}
          {drones.length > 0 && (
            <div className="readout">
              <span className="ro-label">Airborne</span>
              <span className="fleet">{airborne}<span className="muted"> / {drones.length}</span></span>
            </div>
          )}
        </div>
        <div className="top-right">
          {replay && link !== 'live' ? <span className="tag replay">Replay · {replay.bag}</span> : null}
          {paused && <span className="tag status-caution" role="status">❚❚ {replay ? 'Replay paused' : 'Simulation paused'}</span>}
          {note && <span className="tag status-caution" role="status">{note}</span>}
          <span className={`status status-${lk.cls}`} role="status" data-essential><span aria-hidden="true">{lk.icon}</span> {lk.word}</span>
          <span className="hint"><kbd>?</kbd> keys · <kbd>P</kbd> presenter</span>
        </div>
      </header>
      <CriticalBanner alert={banner} onAck={() => banner && setAckId(banner.id)} />
      <section className="content">
        <div className="map-col">
          {view === '2d' ? (
            <MapView latest={latest} tracks={tracks} trails={trails} theme={theme} preview={mapPreview} selected={selected}
              follow={follow} heightMaxM={hMax} env={env} presenter={presenter} edit={edit} />
          ) : (
            <Scene3D latest={latest} tracks={tracks} trails={trails} preview={mapPreview} selected={selected} follow={follow} heightMaxM={hMax} />
          )}
          <div className="view-tag" aria-live="polite">{view === '2d' ? '2D map' : '3D view'} (M){follow ? ` · following drone ${selected} (F)` : ''}</div>
        </div>
        <section className="side">
          {/* panels cover the side column so the whole map stays visible and clickable */}
          {overlay === 'scenario' && (
            <ScenarioPanel n={n} canInject={canInject} inject={inject} events={events} env={env} onClose={() => setOverlay(null)} />
          )}
          {overlay === 'mission' && (
            <MissionPanel preview={preview?.m ?? null} n={n} publish={publish} edit={edit} setEdit={setEdit}
              onClose={() => setOverlay(null)} />
          )}
          <section className="cards" aria-label="Telemetry">
            {drones.map((d) => (
              <TelemetryCard key={d.id} d={d} ageS={ageOf(d.age_s)} alert={recentAlert(d.id)} agent={preview?.m.drones[String(d.id)]} env={env}
                heightMaxM={hMax} selected={d.id === selected} onSelect={() => setSelected(d.id)} />
            ))}
            {!drones.length && (
              <p className="empty">
                {link === 'live' ? (replay ? 'Replay: waiting for telemetry in the bag…' : 'Connected. Waiting for telemetry…')
                  : link === 'connecting' ? 'Connecting to the simulator…' : 'Simulator not reachable (start tools/swarm.sh --feed). Retrying every 2 s.'}
              </p>
            )}
          </section>
          <section className="lower">
            <CameraFeed cameras={cameras} camTopics={camTopics} camTick={camTick} k={selected} simT={simT} paused={paused} link={link} />
            <EventLog alerts={alerts} max={presenter ? 4 : 7} />
          </section>
        </section>
      </section>
      <Timeline alerts={alerts} simT={simT} replay={replay}
        onSeek={(pos) => publish('/replay/control', { cmd: 'seek', pos })} onToggle={togglePause} />
      {overlay === 'checklist' && <Checklist swarm={swarm} auto={demo} onClose={() => { setDemo(false); setOverlay(null); }}
        onAllPassed={() => {
          // ./demo.sh: the drones wait on the ground with the scenario's mission loaded; start it
          // only once every check passed (the ground station refuses if a mission already ran)
          if (preview?.m.mission?.state === 'standby') publish('/gcs/mission_cmd', { cmd: 'start' });
        }} />}
      {overlay === 'debrief' && <Debrief data={debriefData(preview?.m ?? null, alerts, airborneT, simT, closestD)} onClose={() => setOverlay(null)} />}
      {overlay === 'help' && <Help onClose={() => setOverlay(null)} />}
    </main>
  );
}
