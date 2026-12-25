'use client';
// The dashboard: header bar; mission story block over the map (or 3D view, M) on the left; the six
// drone cards, events and the selected drone on the right; the timeline band along the bottom. Overlays: scenario (S), mission (N), checklist (C),
// debrief (D), help (?). Presenter mode (P) is the same screen, full screen, with larger minimum
// text and fewer details. Space pauses the simulation (Gazebo; PX4 lockstep holds, D-037) or the
// replay.
import dynamic from 'next/dynamic';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import DroneCard from '@/components/DroneCard';
import DroneIcon from '@/components/DroneIcon';
import Spotlight from '@/components/Spotlight';
import ScenarioPanel from '@/components/ScenarioPanel';
import MissionPanel from '@/components/MissionPanel';
import Checklist from '@/components/Checklist';
import { CriticalBanner, Debrief, debriefData, EventLog, fmtT, Help, Timeline } from '@/components/Panels';
import type { EditMode } from '@/components/MapView';
import { toEnu, useTelemetry, type Link } from '@/lib/telemetry';
import type { Alert } from '@/lib/telemetry';
import { heightMax } from '@/lib/design';

const MapView = dynamic(() => import('@/components/MapView'), { ssr: false });
const Scene3D = dynamic(() => import('@/components/Scene3D'), { ssr: false });

const SCALE_MIN = 0.7, SCALE_MAX = 1.6, SCALE_STEP = 0.1;
const BANNER_S = 12;            // critical banner: until acknowledged, at most this long (>= 8 s)
const LINK_TEXT: Record<Link, string> = { live: 'Connected', connecting: 'Connecting', offline: 'Offline, retrying' };
const COMPASS_WORD = ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west'];
const NUM_WORD = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine'];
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
          // also when a button still has the focus from a click: the banner comes first
          if (banner) { e.preventDefault(); setAckId(banner.id); }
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
  }, [scale, applyScale, togglePause, banner]);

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

  // the headline and sentence of the story block, from the mission state and the latest event
  const doneN = Object.values(preview?.m.drones ?? {}).filter((x) => x.st === 'landed').length;
  const failedN = Object.values(preview?.m.drones ?? {}).filter((x) => x.st === 'failed').length;
  const kind = ms?.type === 'formation' ? 'Formation' : 'Survey';
  let headline: React.ReactNode, sentence: string;
  if (!drones.length) {
    headline = link === 'live' ? <>Waiting for <span className="blue">drones</span></> : <>Not <span className="blue">connected</span></>;
    sentence = link === 'live' ? (replay ? 'Replay: waiting for telemetry in the recording.' : 'Connected. Waiting for telemetry.')
      : link === 'connecting' ? 'Connecting to the simulator.' : 'Simulator not reachable (start tools/swarm.sh --feed). Retrying every 2 s.';
  } else {
    const st = ms?.state;
    headline = st === 'running' ? <>{kind} <span className="blue">running</span></>
      : st === 'paused' ? <>{kind} <span className="blue">paused</span></>
      : st === 'done' || (doneN + failedN === drones.length && airborneT != null) ? <>Mission <span className="blue">complete</span></>
      : st === 'standby' ? <>Ready for <span className="blue">take-off</span></>
      : <>{NUM_WORD[drones.length] ?? drones.length} drones <span className="blue">online</span></>;
    const parts: string[] = [];
    const active = drones.length - failedN;
    const place = sim?.world ? sim.world.charAt(0).toUpperCase() + sim.world.slice(1) : null;
    const word = NUM_WORD[active] ?? String(active);
    const many = active === 1 ? 'drone is' : 'drones are';
    parts.push(st === 'running' ? `${word} ${many} ${ms?.type === 'formation' ? 'flying in formation' : 'mapping'}${place ? ` ${ms?.type === 'formation' ? 'over ' : ''}${place}` : ''}.`
      : `${NUM_WORD[drones.length] ?? drones.length} ${drones.length === 1 ? 'drone' : 'drones'}${place ? ` at ${place}` : ''}, ${airborne ? `${airborne} in the air` : 'all on the ground'}.`);
    if (failedN) parts.push(`${NUM_WORD[failedN] ?? failedN} dropped out.`);
    const w = env?.wind;
    if (w && w.speed >= 0.3) parts.push(`Wind ${w.speed.toFixed(0)} m/s from the ${COMPASS_WORD[Math.round(w.dir / 45) % 8]}.`);
    sentence = parts.join(' ');
  }
  const selD = drones.find((d) => d.id === selected);
  const rows = [drones.slice(0, 3), drones.slice(3, 6)];
  const ov = (o: Overlay) => () => setOverlay((x) => (x === o ? null : o));

  return (
    <main className={`screen${presenter ? ' presenter' : ''}`}>
      <header className="topbar">
        <div className="wordmark" aria-label="swarmsim">
          <DroneIcon className="mark" />
          <span className="display">Swarmsim</span>
        </div>
        <nav className="nav" aria-label="Views and panels">
          <button aria-pressed={view === '2d'} onClick={() => setView('2d')}>Map</button>
          <button aria-pressed={view === '3d'} onClick={() => setView('3d')}>3D</button>
          <button aria-pressed={overlay === 'mission'} onClick={() => setOverlay((o) => { if (o === 'mission') setEdit(null); return o === 'mission' ? null : 'mission'; })}>Mission</button>
          <button aria-pressed={overlay === 'scenario'} onClick={ov('scenario')}>Scenario</button>
          <button aria-pressed={overlay === 'checklist'} onClick={ov('checklist')}>Checklist</button>
          <button aria-pressed={overlay === 'debrief'} onClick={ov('debrief')}>Debrief</button>
          <button aria-pressed={overlay === 'help'} onClick={ov('help')}>Keys</button>
        </nav>
        <div className="topstate">
          {note && <span role="status">{note}</span>}
          {paused && <span role="status">❚❚ {replay ? 'Replay paused' : 'Simulation paused'}</span>}
          <span className={link} role="status" data-essential><span className="dot" aria-hidden="true" />{replay ? `Replay${replay.rate !== 1 ? ` · ${replay.rate}×` : ''}` : LINK_TEXT[link]}</span>
        </div>
        <button className="slant-btn play" onClick={togglePause} disabled={!replay && !sim}>{paused ? '▶ Resume' : '❚❚ Pause'}</button>
      </header>
      <section className="content">
        <div className="left">
          <section className="story" aria-label="Mission">
            <h2 className="display" data-essential>{headline}</h2>
            <div>
              <p>{sentence}</p>
              <div className="links">
                <button className="link" onClick={ov('mission')}>Mission plan</button>
                <button className="link" onClick={() => setFollow((f) => !f)}>{follow ? 'Stop following' : `Follow drone ${selected}`}</button>
              </div>
            </div>
            <div className="figs">
              <div className="fig"><span className="k">Sim time</span><span className="v sim-time" aria-label="Sim time" data-essential>{simT != null ? fmtT(simT) : '–:––'}</span></div>
              <div className="fig"><span className="k">Coverage</span><span className="v coverage" aria-label="Coverage" data-essential>{cov != null ? (cov * 100).toFixed(0) : '–'}<small>%</small></span></div>
              <div className="fig"><span className="k">Airborne</span><span className="v">{airborne}<small>/{drones.length || n}</small></span></div>
            </div>
          </section>
          <div className="mapwrap">
            {view === '2d' ? (
              <MapView latest={latest} tracks={tracks} trails={trails} preview={mapPreview} selected={selected}
                follow={follow} heightMaxM={hMax} env={env} presenter={presenter} frozen={frozen} edit={edit} />
            ) : (
              <Scene3D latest={latest} tracks={tracks} trails={trails} preview={mapPreview} selected={selected} follow={follow} heightMaxM={hMax} />
            )}
            <CriticalBanner alert={banner} onAck={() => banner && setAckId(banner.id)} />
            <div className="view-tag" aria-live="polite">{view === '2d' ? '2D map' : '3D view'} · M{follow ? ` · following drone ${selected} · F` : ''}</div>
          </div>
        </div>
        <section className="right" aria-label="The swarm">
          {rows.map((row, ri) => (
            <div key={ri} className={`cards-row${ri ? ' second' : ''}`} style={{ gridRow: ri === 0 ? 1 : 3 }}>
              {row.map((d) => (
                <DroneCard key={d.id} d={d} ageS={ageOf(d.age_s)} alert={recentAlert(d.id)} agent={preview?.m.drones[String(d.id)]}
                  selected={d.id === selected} onSelect={() => setSelected(d.id)} alt={(d.id + ri) % 2 === 0} />
              ))}
              {!row.length && ri === 0 && <div className="dcard empty" style={{ gridColumn: '1 / -1' }}>No drones yet.</div>}
            </div>
          ))}
          <div className="swarm-band" style={{ gridRow: 2 }} aria-hidden="true">
            <div className="inner">
              <h2 className="display-tilt">The <span className="blue">swarm</span></h2>
              <span className="count"><b>{drones.length || '–'}</b> drones · <b>{airborne}</b> airborne{failedN ? <> · <b>{failedN}</b> out</> : null}</span>
            </div>
          </div>
          <section className="lower" style={{ gridRow: 4 }}>
            <EventLog alerts={alerts} max={presenter ? 5 : 7} />
            <Spotlight d={selD} k={selected} cameras={cameras} camTopics={camTopics} camTick={camTick} simT={simT} paused={paused} link={link} env={env} />
          </section>
          {overlay === 'scenario' && (
            <ScenarioPanel n={n} canInject={canInject} inject={inject} events={events} env={env} onClose={() => setOverlay(null)} />
          )}
          {overlay === 'mission' && (
            <MissionPanel preview={preview?.m ?? null} n={n} publish={publish} edit={edit} setEdit={setEdit}
              onClose={() => setOverlay(null)} />
          )}
        </section>
      </section>
      <Timeline alerts={alerts} simT={simT} replay={replay}
        onSeek={(pos) => publish('/replay/control', { cmd: 'seek', pos })} />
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
