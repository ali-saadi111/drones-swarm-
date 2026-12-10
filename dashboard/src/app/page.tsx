'use client';
import dynamic from 'next/dynamic';
import { useCallback, useEffect, useState } from 'react';
import TelemetryCard from '@/components/TelemetryCard';
import ScenarioPanel from '@/components/ScenarioPanel';
import { useTelemetry, type Link } from '@/lib/telemetry';

const MapView = dynamic(() => import('@/components/MapView'), { ssr: false });

const SCALE_MIN = 0.7, SCALE_MAX = 1.6, SCALE_STEP = 0.1;
const LINK_TEXT: Record<Link, { icon: string; word: string; cls: string }> = {
  live: { icon: '●', word: 'Live', cls: 'ok' },
  connecting: { icon: '◌', word: 'Connecting', cls: 'caution' },
  offline: { icon: '■', word: 'Offline, retrying', cls: 'critical' },
};

export default function Page() {
  const { frame, link, tracks, latest, events, env, canInject, inject, mapPreview, mapInfo } = useTelemetry(4);
  const [panel, setPanel] = useState(false);
  const [theme, setTheme] = useState<'dark' | 'light'>('dark');
  const [scale, setScale] = useState(1);
  const [now, setNow] = useState(0);

  useEffect(() => {
    setTheme((document.documentElement.dataset.theme as 'dark' | 'light') || 'dark');
    setScale(parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--scale')) || 1);
  }, []);

  const applyScale = useCallback((s: number) => {
    const v = Math.round(Math.min(SCALE_MAX, Math.max(SCALE_MIN, s)) * 10) / 10;
    document.documentElement.style.setProperty('--scale', String(v));
    localStorage.setItem('dash.scale', String(v));
    setScale(v);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === 't' || e.key === 'T') {
        const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
        document.documentElement.dataset.theme = next;
        localStorage.setItem('dash.theme', next);
        setTheme(next);
      } else if (e.key === 's' || e.key === 'S') {
        setPanel((p) => !p);
      } else if (e.key === '+' || e.key === '=') {
        applyScale(scale + SCALE_STEP);
      } else if (e.key === '-' || e.key === '_') {
        applyScale(scale - SCALE_STEP);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [scale, applyScale]);

  // Card ages tick with the 4 Hz frame updates and a 2 Hz clock (so stale data keeps dimming).
  useEffect(() => {
    const i = setInterval(() => setNow(performance.now()), 500);
    return () => clearInterval(i);
  }, []);

  const drones = frame?.drones ?? [];
  const lk = LINK_TEXT[link];
  const tNow = Math.max(now, frame?.receivedAt ?? 0);
  const ageOf = (a: number | null) => (a == null || !frame ? null : a + Math.max(0, tNow - frame.receivedAt) / 1000);
  const rows = Math.max(1, Math.ceil(drones.length / 2));
  // newest injected event, shown for 12 s
  const ev = events.length ? events[events.length - 1] : null;
  const evFresh = ev && frame && frame.t - ev.t_sim < 12 && frame.t >= ev.t_sim - 1;

  return (
    <main className="screen">
      <header className="topbar">
        <h1 className="title">Swarm</h1>
        <span className="meta">
          {drones.length ? `${drones.length} drones` : 'No drones yet'}
          {frame ? ` · ${frame.mode} sensors · sim time ${frame.t.toFixed(1)} s` : ''}
        </span>
        <span className={`status status-${lk.cls}`} role="status">
          <span aria-hidden="true">{lk.icon}</span> {lk.word}
        </span>
        {evFresh && ev && (
          <span className={`event-tag status-${ev.ok ? 'caution' : 'critical'}`} role="alert">
            ▲ {ev.target} · {ev.action.replace(/_/g, ' ')}
          </span>
        )}
        <span className="hint">S scenario · T theme · + − size {Math.round(scale * 100)} %</span>
      </header>
      <section className="content">
        <div className="map-col">
          <MapView latest={latest} tracks={tracks} theme={theme} preview={mapPreview} />
          {mapInfo && (
            <div className="map-info" role="status">
              Map {mapInfo.voxels.toLocaleString()} cells
              {mapInfo.covered != null && <> · coverage {(mapInfo.covered * 100).toFixed(1)} % · {mapInfo.photos} photos</>}
            </div>
          )}
          {panel && (
            <ScenarioPanel n={drones.length || 6} canInject={canInject} inject={inject} events={events} env={env}
              onClose={() => setPanel(false)} />
          )}
        </div>
        <section className="cards" style={{ gridTemplateRows: `repeat(${rows}, minmax(0, 1fr))` }} aria-label="Telemetry">
          {drones.map((d) => <TelemetryCard key={d.id} d={d} ageS={ageOf(d.age_s)} />)}
          {!drones.length && (
            <p className="empty">
              {link === 'live' ? 'Connected. Waiting for telemetry…' : 'Waiting for the simulator (tools/swarm.sh --feed)…'}
            </p>
          )}
        </section>
      </section>
    </main>
  );
}
