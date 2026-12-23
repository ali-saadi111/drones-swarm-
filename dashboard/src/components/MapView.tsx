'use client';
// The 2D map. Layers, bottom to top: basemap (Mapbox satellite with NEXT_PUBLIC_MAPBOX_TOKEN from
// dashboard/.env.local, else the simulated world's own basemap labelled as a fallback), photo
// footprints, mapped cells by height, each drone's survey partition (outlined in its colour, with
// its number), planned paths (dashed, on a dark casing), trails (last 120 s, on a casing),
// fixed-size numbered markers moving smoothly between 4 Hz samples, and the mission being drawn.
// No tiles are cached by us: Mapbox's terms restrict caching (docs/DASHBOARD.md), so the browser
// only keeps what Mapbox's own HTTP headers allow.
import { useEffect, useRef, useState, type MutableRefObject } from 'react';
import type { EnvState, Frame, MapPreview, Track, TrailPt } from '@/lib/telemetry';
import { interpolate, mPerDegLat, mPerDegLon, RAD } from '@/lib/telemetry';
import { droneColor, droneInk, heightColor, HEIGHT_STOPS, staleOpacity } from '@/lib/design';

const TOKEN = process.env.NEXT_PUBLIC_MAPBOX_TOKEN || '';

type Basemap = {
  name: string; size_m: number; anchor: { lat: number; lon: number; alt: number };
  attribution: string; img: HTMLImageElement;
};
type MapboxLike = {
  project: (ll: [number, number]) => { x: number; y: number };
  unproject: (p: [number, number]) => { lat: number; lng: number };
  on: (ev: string, cb: (e: { error?: { status?: number } }) => void) => void;
  remove: () => void;
  easeTo: (o: { center: [number, number]; duration: number }) => void;
};
export type EditMode = { kind: 'area' | 'waypoints'; points: [number, number][]; onPoint: (enu: [number, number]) => void } | null;

type Props = {
  latest: MutableRefObject<Frame | null>;
  tracks: MutableRefObject<Map<number, Track>>;
  trails: MutableRefObject<Map<number, TrailPt[]>>;
  theme: 'dark' | 'light';
  preview: MutableRefObject<MapPreview | null>;
  selected: number | null;
  follow: boolean;
  heightMaxM: number;
  env: EnvState | null;
  presenter: boolean;
  edit: EditMode;
};

type View = { lat0: number; lon0: number; mPerPx: number };

function cssVar(el: Element, name: string) {
  return getComputedStyle(el).getPropertyValue(name).trim();
}
const COMPASS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];

// Survey partition of each drone: its lanes (by the ground station's lane -> drone record),
// merged into contiguous blocks; returns [drone, corners (ENU)] per block.
export function partitions(mp: MapPreview): [number, [number, number][]][] {
  const plan = mp.plan;
  if (!plan?.lanes.length || !plan.width_m) return [];
  const [, a0, b0] = plan.lanes[0];
  const L = Math.hypot(b0[0] - a0[0], b0[1] - a0[1]) || 1;
  const d: [number, number] = [(b0[0] - a0[0]) / L, (b0[1] - a0[1]) / L];
  const u: [number, number] = [-d[1], d[0]];
  const o = a0;
  const along = (p: number[]) => (p[0] - o[0]) * d[0] + (p[1] - o[1]) * d[1];
  const across = (p: number[]) => (p[0] - o[0]) * u[0] + (p[1] - o[1]) * u[1];
  const lanes = [...plan.lanes].sort((x, y) => x[0] - y[0]);
  const out: [number, [number, number][]][] = [];
  let cur: { k: number; lanes: typeof lanes } | null = null;
  const flush = () => {
    if (!cur) return;
    const cs = cur.lanes.map((l) => across(l[1]));
    const as = cur.lanes.flatMap((l) => [along(l[1]), along(l[2])]);
    const w = plan.width_m! / 2;
    const c0 = Math.min(...cs) - w, c1 = Math.max(...cs) + w, s0 = Math.min(...as), s1 = Math.max(...as);
    const pt = (s: number, c: number): [number, number] => [o[0] + d[0] * s + u[0] * c, o[1] + d[1] * s + u[1] * c];
    out.push([cur.k, [pt(s0, c0), pt(s1, c0), pt(s1, c1), pt(s0, c1)]]);
  };
  for (const l of lanes) {
    const k = plan.owner?.[String(l[0])];
    if (k == null) { flush(); cur = null; continue; }
    if (cur && cur.k === k) cur.lanes.push(l);
    else { flush(); cur = { k, lanes: [l] }; }
  }
  flush();
  return out;
}

export default function MapView(p: Props) {
  const { latest, tracks, trails, theme, preview, selected, follow, heightMaxM, env, presenter, edit } = p;
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const mapDiv = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapboxLike | null>(null);
  const unproject = useRef<((x: number, y: number) => [number, number] | null) | null>(null);
  const [mapboxReady, setMapboxReady] = useState(false);
  const [mapboxFailed, setMapboxFailed] = useState(false);
  const fallback = !TOKEN || mapboxFailed;
  const [basemap, setBasemap] = useState<Basemap | null>(null);
  const live = useRef({ selected, follow, heightMaxM, presenter, edit });
  useEffect(() => { live.current = { selected, follow, heightMaxM, presenter, edit }; }, [selected, follow, heightMaxM, presenter, edit]);

  // The simulated world's basemap + anchor (absent on PX4's flat worlds).
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const r = await fetch('/world/basemap.json', { cache: 'no-store' });
        if (!r.ok) return;
        const meta = await r.json();
        const img = new Image();
        img.src = '/world/basemap.jpg';
        await img.decode();
        if (!cancelled) setBasemap({ ...meta, img });
      } catch { /* no basemap: grid fallback */ }
    })();
    return () => { cancelled = true; };
  }, []);

  // Mapbox basemap (only when a token exists).
  useEffect(() => {
    if (!TOKEN || !mapDiv.current) return;
    let cancelled = false;
    (async () => {
      try {
        const mapboxgl = (await import('mapbox-gl')).default;
        await import('mapbox-gl/dist/mapbox-gl.css');
        if (cancelled || !mapDiv.current) return;
        mapboxgl.accessToken = TOKEN;
        const f = latest.current?.drones.find((d) => d.lat != null);
        const c: [number, number] = basemap ? [basemap.anchor.lon, basemap.anchor.lat] : f ? [f.lon!, f.lat!] : [0, 0];
        const map = new mapboxgl.Map({ container: mapDiv.current, style: 'mapbox://styles/mapbox/satellite-streets-v12',
          center: c, zoom: basemap ? 16 : 18, attributionControl: true }) as unknown as MapboxLike;
        map.on('load', () => setMapboxReady(true));
        map.on('error', (e) => { if (e?.error?.status === 401) setMapboxFailed(true); });
        mapRef.current = map;
      } catch {
        setMapboxFailed(true);
      }
    })();
    return () => {
      cancelled = true;
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, [latest, basemap]);

  // Render loop, every animation frame.
  useEffect(() => {
    const cv = canvas.current!;
    const ctx = cv.getContext('2d')!;
    let raf = 0;
    let view: View | null = null;
    let frames = 0;
    let winStart = performance.now();
    const w = window as unknown as Record<string, unknown> & { __dashFrameTimes: number[] };
    w.__dashFps = 0;
    w.__dashFrameTimes = [];
    let lastT = performance.now();

    const draw = (now: number) => {
      raf = requestAnimationFrame(draw);
      const dt = now - lastT;
      lastT = now;
      frames++;
      if (w.__dashFrameTimes.length < 4000) w.__dashFrameTimes.push(dt);
      if (now - winStart >= 1000) {
        w.__dashFps = Math.round((frames * 1000) / (now - winStart));
        frames = 0;
        winStart = now;
      }
      const L = live.current;
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const W = cv.clientWidth, H = cv.clientHeight;
      if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) {
        cv.width = Math.round(W * dpr);
        cv.height = Math.round(H * dpr);
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);
      const root = wrap.current!;
      const fs = parseFloat(getComputedStyle(document.documentElement).fontSize);
      const minPx = L.presenter ? (20 * window.innerHeight) / 1080 : 0;
      const tfs = (k: number) => Math.round(Math.max(minPx, k * fs));
      const frame = latest.current;
      const mp = preview.current;
      let drawScale: (() => void) | undefined;   // scale bar + north arrow, drawn last (on top)
      const stats = { markers: 0, trails: 0, paths: 0, partitions: 0, cells: 0, footprints: 0, xy: [] as number[][] };

      const pts: { id: number; lat: number; lon: number; age: number | null; alt: number | null; hdg: number | null }[] = [];
      for (const d of frame?.drones ?? []) {
        const q = interpolate(tracks.current.get(d.id), now);
        if (!q) continue;
        const age = d.age_s == null ? null : d.age_s + (now - (frame?.receivedAt ?? now)) / 1000;
        pts.push({ id: d.id, ...q, age, alt: d.alt_m ?? null, hdg: d.heading_deg ?? null });
      }

      let project: (lat: number, lon: number) => [number, number];
      if (!fallback && mapRef.current && mapboxReady) {
        const map = mapRef.current;
        project = (lat, lon) => { const q = map.project([lon, lat]); return [q.x, q.y]; };
        unproject.current = (x, y) => { const q = map.unproject([x, y]); return [q.lat, q.lng]; };
        const sel = pts.find((q) => q.id === L.selected);
        if (L.follow && sel) map.easeTo({ center: [sel.lon, sel.lat], duration: 0 });
      } else {
        const sel = pts.find((q) => q.id === L.selected);
        if (L.follow && sel) {
          // follow camera: the selected drone in the middle, ~160 m of map across the height
          const target = { lat0: sel.lat, lon0: sel.lon, mPerPx: 160 / H };
          view = view ? { lat0: view.lat0 + (target.lat0 - view.lat0) * 0.15, lon0: view.lon0 + (target.lon0 - view.lon0) * 0.15,
            mPerPx: view.mPerPx + (target.mPerPx - view.mPerPx) * 0.08 } : target;
        } else if (pts.length || mp?.area) {
          // fit the drones and the survey area with a margin; ease so the view never jumps
          const ll: [number, number][] = pts.map((q) => [q.lat, q.lon]);
          if (mp?.area) for (const [e, n] of mp.area) ll.push([mp.reference.lat + n / mPerDegLat(mp.reference.lat * RAD), mp.reference.lon + e / mPerDegLon(mp.reference.lat * RAD)]);
          const la = ll.map((x) => x[0]), lo = ll.map((x) => x[1]);
          const lat0 = (Math.min(...la) + Math.max(...la)) / 2, lon0 = (Math.min(...lo) + Math.max(...lo)) / 2;
          const kLat = mPerDegLat(lat0 * RAD), kLon = mPerDegLon(lat0 * RAD);
          let span = basemap ? 120 : 40;
          span = Math.max(span, (Math.max(...la) - Math.min(...la)) * kLat * 1.25 + 30, ((Math.max(...lo) - Math.min(...lo)) * kLon * 1.25 + 30) * (H / W));
          const target = { lat0, lon0, mPerPx: span / H };
          view = view ? { lat0: view.lat0 + (target.lat0 - view.lat0) * 0.05, lon0: view.lon0 + (target.lon0 - view.lon0) * 0.05,
            mPerPx: view.mPerPx + (target.mPerPx - view.mPerPx) * 0.05 } : target;
        }
        const v = view ?? (basemap ? { lat0: basemap.anchor.lat, lon0: basemap.anchor.lon, mPerPx: 2 } : { lat0: 0, lon0: 0, mPerPx: 0.1 });
        const kLat = mPerDegLat(v.lat0 * RAD), kLon = mPerDegLon(v.lat0 * RAD);
        project = (lat, lon) => [W / 2 + ((lon - v.lon0) * kLon) / v.mPerPx, H / 2 - ((lat - v.lat0) * kLat) / v.mPerPx];
        unproject.current = (x, y) => [v.lat0 - ((y - H / 2) * v.mPerPx) / kLat, v.lon0 + ((x - W / 2) * v.mPerPx) / kLon];
        drawScale = drawGrid(ctx, W, H, v.mPerPx, root, fs, tfs, basemap ? () => {
          const [ax, ay] = project(basemap.anchor.lat, basemap.anchor.lon);
          const s = basemap.size_m / v.mPerPx;
          ctx.globalAlpha = theme === 'dark' ? 0.82 : 1;
          ctx.drawImage(basemap.img, ax - s / 2, ay - s / 2, s, s);
          ctx.globalAlpha = 1;
        } : null);
      }

      const casedLine = (path: [number, number][], color: string, width: number, dash: number[] = []) => {
        if (path.length < 2) return;
        ctx.lineJoin = 'round';
        ctx.lineCap = 'round';
        ctx.beginPath();
        path.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.setLineDash([]);
        ctx.strokeStyle = 'rgba(0,0,0,0.85)';
        ctx.lineWidth = width + 0.22 * fs;
        ctx.stroke();
        ctx.setLineDash(dash);
        ctx.strokeStyle = color;
        ctx.lineWidth = width;
        ctx.stroke();
        ctx.setLineDash([]);
      };

      if (mp) {
        const kLa = mPerDegLat(mp.reference.lat * RAD), kLo = mPerDegLon(mp.reference.lat * RAD);
        const en = (e: number, n: number) => project(mp.reference.lat + n / kLa, mp.reference.lon + e / kLo);
        const poly = (q: [number, number][]) => {
          ctx.beginPath();
          q.forEach(([e, n], i) => { const [x, y] = en(e, n); if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y); });
          ctx.closePath();
        };
        for (const [k, fp] of mp.footprints) {
          poly(fp);
          ctx.fillStyle = droneColor(k);
          ctx.globalAlpha = 0.07;
          ctx.fill();
          stats.footprints++;
        }
        ctx.globalAlpha = 1;
        // mapped cells, coloured by height above the ground (the 5th percentile of cell heights)
        const [x0] = en(0, 0), [x1] = en(mp.cell_m, 0);
        const c = Math.max(1.5, Math.abs(x1 - x0));
        const us = mp.points.map((q) => q[2]).sort((a, b) => a - b);
        const ground = us.length ? us[Math.floor(us.length * 0.05)] : 0;
        for (const [e, n, u] of mp.points) {
          const [x, y] = en(e, n);
          ctx.fillStyle = heightColor(u - ground, L.heightMaxM);
          ctx.fillRect(x - c / 2, y - c / 2, c, c);
          stats.cells++;
        }
        // partitions: outline per drone (drone colour on a dark casing) + its number
        for (const [k, corners] of partitions(mp)) {
          const path = [...corners, corners[0]].map(([e, n]) => en(e, n));
          casedLine(path, droneColor(k), 0.18 * fs, [0.9 * fs, 0.35 * fs]);
          const cx = path.slice(0, 4).reduce((s, q) => s + q[0], 0) / 4, cy = path.slice(0, 4).reduce((s, q) => s + q[1], 0) / 4;
          chip(ctx, cx, cy, String(k), droneColor(k), droneInk(k), tfs(0.95), fs);
          stats.partitions++;
        }
        if (mp.area) {
          poly(mp.area);
          ctx.setLineDash([0.5 * fs, 0.35 * fs]);
          ctx.strokeStyle = '#FFFFFF';
          ctx.lineWidth = 2;
          ctx.stroke();
          ctx.setLineDash([]);
        }
        // planned paths: from the drone through its remaining lanes, in flying order
        const lanes = new Map((mp.plan?.lanes ?? []).map((l) => [l[0], l] as const));
        for (const [ks, dd] of Object.entries(mp.drones)) {
          const k = Number(ks);
          if (!dd.q?.length || ['failed', 'landed', 'landing'].includes(dd.st)) continue;
          const me = pts.find((q) => q.id === k);
          const path: [number, number][] = me ? [project(me.lat, me.lon)] : [];
          for (const lid of dd.q) {
            const l = lanes.get(lid);
            if (!l) continue;
            if (!(dd.cur && dd.cur[0] === lid && dd.st === 'survey')) path.push(en(l[1][0], l[1][1]));
            path.push(en(l[2][0], l[2][1]));
          }
          casedLine(path, droneColor(k), 0.16 * fs, [0.35 * fs, 0.35 * fs]);
          stats.paths++;
        }
        if (mp.plan?.waypoints) {
          const path = mp.plan.waypoints.map(([e, n]) => en(e, n));
          casedLine(path, '#FFFFFF', 0.14 * fs, [0.35 * fs, 0.35 * fs]);
          path.forEach(([x, y], i) => chip(ctx, x, y, `W${i + 1}`, '#FFFFFF', '#000000', tfs(0.75), fs));
          stats.paths++;
        }
        // mission being drawn
        if (L.edit && L.edit.points.length) {
          const q = L.edit.points.map(([e, n]) => en(e, n));
          if (L.edit.kind === 'area' && q.length === 2) {
            const [[ax, ay], [bx, by]] = q;
            casedLine([[ax, ay], [bx, ay], [bx, by], [ax, by], [ax, ay]], '#FFFFFF', 0.2 * fs);
          } else {
            casedLine(q, '#FFFFFF', 0.2 * fs);
          }
          q.forEach(([x, y], i) => chip(ctx, x, y, String(i + 1), '#FFFFFF', '#000000', tfs(0.75), fs));
        }
      }

      // trails: last 120 s, drone colour on a casing
      for (const [k, tl] of trails.current) {
        if (tl.length < 2) continue;
        ctx.globalAlpha = 0.9;
        casedLine(tl.map((q) => project(q.lat, q.lon)), droneColor(k), 0.14 * fs);
        ctx.globalAlpha = 1;
        stats.trails++;
      }

      // markers: fixed screen size whatever the zoom
      const r = 1.05 * fs;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      for (const q of pts) {
        const [x, y] = project(q.lat, q.lon);
        ctx.globalAlpha = staleOpacity(q.age);
        if (q.hdg != null) {
          const a = (q.hdg * Math.PI) / 180;
          ctx.strokeStyle = '#000';
          ctx.lineWidth = 0.42 * fs;
          ctx.beginPath();
          ctx.moveTo(x + Math.sin(a) * r, y - Math.cos(a) * r);
          ctx.lineTo(x + Math.sin(a) * r * 1.75, y - Math.cos(a) * r * 1.75);
          ctx.stroke();
          ctx.strokeStyle = droneColor(q.id);
          ctx.lineWidth = 0.22 * fs;
          ctx.stroke();
        }
        if (q.id === L.selected) {
          ctx.beginPath();
          ctx.arc(x, y, r + 0.55 * fs, 0, Math.PI * 2);
          ctx.strokeStyle = cssVar(root, '--accent');
          ctx.lineWidth = 0.2 * fs;
          ctx.stroke();
        }
        ctx.beginPath(); ctx.arc(x, y, r + 0.2 * fs, 0, Math.PI * 2); ctx.fillStyle = '#FFFFFF'; ctx.fill();
        ctx.beginPath(); ctx.arc(x, y, r + 0.08 * fs, 0, Math.PI * 2); ctx.fillStyle = '#000000'; ctx.fill();
        ctx.beginPath(); ctx.arc(x, y, r - 0.04 * fs, 0, Math.PI * 2); ctx.fillStyle = droneColor(q.id); ctx.fill();
        ctx.fillStyle = droneInk(q.id);
        ctx.font = `600 ${tfs(1.05)}px Inter, system-ui, sans-serif`;
        ctx.fillText(String(q.id), x, y + 0.05 * fs);
        if (q.alt != null && Math.abs(q.alt) >= 1) {   // none on the ground: landed drones sit close together
          const label = `${Math.abs(q.alt) < 0.5 ? 0 : q.alt.toFixed(0)} m`;
          ctx.font = `500 ${tfs(0.8)}px Inter, system-ui, sans-serif`;
          const tw = ctx.measureText(label).width + 0.6 * fs;
          const th = Math.max(1.24 * fs, tfs(0.8) * 1.3);
          const ty = y + r + 0.35 * fs + th / 2;
          ctx.fillStyle = cssVar(root, '--map-tag-bg');
          roundRect(ctx, x - tw / 2, ty - th / 2, tw, th, 0.3 * fs);
          ctx.fill();
          ctx.fillStyle = cssVar(root, '--map-tag-text');
          ctx.fillText(label, x, ty + 0.04 * fs);
        }
        ctx.globalAlpha = 1;
        stats.markers++;
        stats.xy.push([+x.toFixed(2), +y.toFixed(2)]);              // per frame: interpolation test
      }
      if (!pts.length) {
        ctx.fillStyle = cssVar(root, '--text-muted');
        ctx.font = `500 ${tfs(1.1)}px Inter, system-ui, sans-serif`;
        ctx.fillText(frame ? 'No drone has a position yet…' : 'Waiting for drone positions…', W / 2, H / 2);
      }
      ctx.globalAlpha = 1; ctx.setLineDash([]);
      drawScale?.();
      w.__dashMap = stats;
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [latest, tracks, trails, fallback, mapboxReady, theme, basemap, preview]);

  const onClick = (e: React.MouseEvent) => {
    const ed = live.current.edit, mp = preview.current;
    if (!ed || !mp || !unproject.current) return;
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    const ll = unproject.current(e.clientX - r.left, e.clientY - r.top);
    if (!ll) return;
    ed.onPoint([(ll[1] - mp.reference.lon) * mPerDegLon(mp.reference.lat * RAD), (ll[0] - mp.reference.lat) * mPerDegLat(mp.reference.lat * RAD)]);
  };

  const wind = env?.wind;
  // display option for recordings (localStorage dash.basemapLabel = 'neutral'): same map, the
  // label names the imagery instead of the missing token. The app's default stays explicit.
  const neutralLabel = typeof window !== 'undefined' && localStorage.getItem('dash.basemapLabel') === 'neutral';
  const windTo = wind ? (wind.dir + 180) % 360 : 0;
  return (
    <div ref={wrap} className={`map${edit ? ' editing' : ''}`} aria-label="Map of drone positions" onClick={onClick}>
      {!fallback && <div ref={mapDiv} className="map-base" />}
      <canvas ref={canvas} className="map-overlay" />
      <div className="map-tl">
        {fallback && (
          <div className="map-badge" role="status">
            <span aria-hidden="true">◇</span>{' '}
            {basemap ? (neutralLabel ? `Local basemap · swisstopo imagery · world "${basemap.name}"` : `Fallback map (no Mapbox token): simulated world "${basemap.name}"`)
              : 'Fallback map (no Mapbox token): local grid in metres'}
          </div>
        )}
        <MapInfo preview={preview} />
      </div>
      <div className="map-wind" role="status" aria-label="Wind" data-essential>
        {wind ? (
          <>
            <svg viewBox="-10 -10 20 20" aria-hidden="true" style={{ transform: `rotate(${windTo}deg)` }}>
              <path d="M0 -8 L5 2 L1.5 1 L1.5 8 L-1.5 8 L-1.5 1 L-5 2 Z" />
            </svg>
            <span>
              {wind.speed < 0.3 ? 'Wind calm' : `Wind ${wind.speed.toFixed(1)} m/s from ${COMPASS[Math.round(wind.dir / 45) % 8]}`}
              {wind.turb !== 'none' ? ` · ${wind.turb} turbulence` : ''}{wind.gust_rate > 0 ? ' · gusts' : ''}
            </span>
          </>
        ) : <span className="muted">Wind: no environment data</span>}
      </div>
      <div className="map-legend" aria-label="Height colours">
        <span className="legend-title">Height</span>
        <span className="ramp" style={{ background: `linear-gradient(90deg, ${HEIGHT_STOPS.join(',')})` }} />
        <span className="legend-scale"><span>0 m</span><span>{heightMaxM} m</span></span>
      </div>
      {edit && (
        <div className="map-edit-hint" role="status">
          {edit.kind === 'area' ? 'Click two opposite corners of the survey area' : 'Click to add waypoints'}
        </div>
      )}
      {basemap && <div className="map-attribution">{basemap.attribution}</div>}
    </div>
  );
}

function MapInfo({ preview }: { preview: MutableRefObject<MapPreview | null> }) {
  const [m, setM] = useState<MapPreview | null>(null);
  useEffect(() => { const i = setInterval(() => setM(preview.current), 1000); return () => clearInterval(i); }, [preview]);
  if (!m) return null;
  return (
    <div className="map-info" role="status">
      Map {m.voxels_full.toLocaleString()} cells
      {m.coverage && <> · coverage {(m.coverage.covered * 100).toFixed(1)} % · {m.coverage.photos} photos</>}
    </div>
  );
}

function chip(ctx: CanvasRenderingContext2D, x: number, y: number, text: string, bg: string, ink: string, px: number, fs: number) {
  ctx.font = `700 ${px}px Inter, system-ui, sans-serif`;
  const w = Math.max(px * 1.6, ctx.measureText(text).width + 0.8 * fs);
  const h = px * 1.6;
  ctx.fillStyle = '#000000';
  roundRect(ctx, x - w / 2 - 2, y - h / 2 - 2, w + 4, h + 4, h / 2 + 2);
  ctx.fill();
  ctx.fillStyle = bg;
  roundRect(ctx, x - w / 2, y - h / 2, w, h, h / 2);
  ctx.fill();
  ctx.fillStyle = ink;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, x, y + 1);
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function drawGrid(ctx: CanvasRenderingContext2D, W: number, H: number, mPerPx: number, root: Element, fs: number,
  tfs: (k: number) => number, drawBase: (() => void) | null): () => void {
  ctx.fillStyle = cssVar(root, '--map-bg');
  ctx.fillRect(0, 0, W, H);
  if (drawBase) drawBase();
  const target = (5 * fs) * mPerPx;
  const p = Math.pow(10, Math.floor(Math.log10(target)));
  const step = [1, 2, 5, 10].map((k) => k * p).find((s) => s >= target) ?? 10 * p;
  const px = step / mPerPx;
  if (!drawBase) {
    ctx.lineWidth = 1;
    ctx.strokeStyle = cssVar(root, '--map-grid');
    ctx.beginPath();
    for (let x = (W / 2) % px; x < W; x += px) { ctx.moveTo(Math.round(x) + 0.5, 0); ctx.lineTo(Math.round(x) + 0.5, H); }
    for (let y = (H / 2) % px; y < H; y += px) { ctx.moveTo(0, Math.round(y) + 0.5); ctx.lineTo(W, Math.round(y) + 0.5); }
    ctx.stroke();
  }
  // scale bar and north arrow, on backing chips so they read over imagery and map cells
  return () => {
  const lfs = tfs(0.85);
  const x0 = 1.2 * fs, y0 = H - 1.4 * fs;
  ctx.font = `500 ${lfs}px Inter, system-ui, sans-serif`;
  const label = `${step >= 1 ? step : step.toFixed(1)} m`;
  const lw = ctx.measureText(label).width;
  ctx.fillStyle = cssVar(root, '--map-tag-bg');
  roundRect(ctx, x0 - 0.6 * fs, y0 - lfs - 0.5 * fs, px + lw + 1.8 * fs, lfs + 1.1 * fs, 0.3 * fs);
  ctx.fill();
  roundRect(ctx, W - 2.6 * fs, 0.5 * fs, 2.0 * fs, 1.6 * fs + lfs, 0.3 * fs);
  ctx.fill();
  ctx.strokeStyle = cssVar(root, '--text');
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(x0, y0 - 0.4 * fs); ctx.lineTo(x0, y0); ctx.lineTo(x0 + px, y0); ctx.lineTo(x0 + px, y0 - 0.4 * fs);
  ctx.stroke();
  ctx.fillStyle = cssVar(root, '--text');
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
  ctx.fillText(label, x0 + px + 0.5 * fs, y0);
  const nx = W - 1.6 * fs, ny = 1.5 * fs;
  ctx.beginPath();
  ctx.moveTo(nx, ny - 0.7 * fs); ctx.lineTo(nx + 0.45 * fs, ny + 0.3 * fs); ctx.lineTo(nx - 0.45 * fs, ny + 0.3 * fs);
  ctx.closePath();
  ctx.fill();
  ctx.textAlign = 'center';
  ctx.fillText('N', nx, ny + 0.6 * fs + lfs);
  ctx.textBaseline = 'middle';
  };
}
