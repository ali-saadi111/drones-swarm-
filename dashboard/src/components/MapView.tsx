'use client';
// The map: every drone as a numbered, coloured marker of fixed screen size, moving smoothly
// (interpolated between 4 Hz telemetry samples). With NEXT_PUBLIC_MAPBOX_TOKEN set (only in
// dashboard/.env.local) the basemap is Mapbox satellite, centred on the world's anchor; without it
// the fallback map draws the simulated world's own basemap (orthophoto + hillshade + buildings
// from tools/build_world.py, served by /world/basemap.*) or, for PX4's flat worlds, a grid in
// metres, and says it is a fallback.
import { useEffect, useRef, useState, type MutableRefObject } from 'react';
import type { Frame, MapPreview, Track } from '@/lib/telemetry';
import { interpolate } from '@/lib/telemetry';
import { droneColor, droneInk, heightColor, HEIGHT_MAX_M, HEIGHT_STOPS, staleOpacity } from '@/lib/design';

const TOKEN = process.env.NEXT_PUBLIC_MAPBOX_TOKEN || '';
// metres per degree at latitude phi (WGS84 series; cm-level over a few km)
const mPerDegLat = (phi: number) => 111132.92 - 559.82 * Math.cos(2 * phi) + 1.175 * Math.cos(4 * phi);
const mPerDegLon = (phi: number) => 111412.84 * Math.cos(phi) - 93.5 * Math.cos(3 * phi);
const RAD = Math.PI / 180;

type Basemap = {
  name: string; size_m: number; anchor: { lat: number; lon: number; alt: number };
  attribution: string; img: HTMLImageElement;
};

type Props = {
  latest: MutableRefObject<Frame | null>;
  tracks: MutableRefObject<Map<number, Track>>;
  theme: 'dark' | 'light';
  preview?: MutableRefObject<MapPreview | null>;
};

type View = { lat0: number; lon0: number; mPerPx: number };

function cssVar(el: Element, name: string) {
  return getComputedStyle(el).getPropertyValue(name).trim();
}

export default function MapView({ latest, tracks, theme, preview }: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const mapDiv = useRef<HTMLDivElement>(null);
  const mapRef = useRef<any>(null);
  const [mapboxReady, setMapboxReady] = useState(false);
  const [mapboxFailed, setMapboxFailed] = useState(false);
  const fallback = !TOKEN || mapboxFailed;
  const [basemap, setBasemap] = useState<Basemap | null>(null);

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
        const map = new mapboxgl.Map({
          container: mapDiv.current,
          style: 'mapbox://styles/mapbox/satellite-streets-v12',
          center: c,
          zoom: basemap ? 16 : 18,
          attributionControl: true,
        });
        map.on('load', () => setMapboxReady(true));
        map.on('error', (e: any) => {
          if (e?.error?.status === 401) setMapboxFailed(true);
        });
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

  // Render loop: fallback grid (if no Mapbox) + markers, every animation frame.
  useEffect(() => {
    const cv = canvas.current!;
    const ctx = cv.getContext('2d')!;
    let raf = 0;
    let view: View | null = null;
    let frames = 0;
    let winStart = performance.now();
    const w = window as any;
    w.__dashFps = 0;
    w.__dashFrameTimes = [];
    let lastT = performance.now();

    const draw = (now: number) => {
      raf = requestAnimationFrame(draw);
      const dt = now - lastT;
      lastT = now;
      frames++;
      if (w.__dashFrameTimes.length < 2000) w.__dashFrameTimes.push(dt);
      if (now - winStart >= 1000) {
        w.__dashFps = Math.round((frames * 1000) / (now - winStart));
        frames = 0;
        winStart = now;
      }

      const dpr = window.devicePixelRatio || 1;
      const W = cv.clientWidth, H = cv.clientHeight;
      if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) {
        cv.width = Math.round(W * dpr);
        cv.height = Math.round(H * dpr);
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);
      const root = wrap.current!;
      const fs = parseFloat(getComputedStyle(document.documentElement).fontSize);
      const frame = latest.current;

      // Positions now (interpolated).
      const pts: { id: number; lat: number; lon: number; age: number | null; alt: number | null; hdg: number | null }[] = [];
      for (const d of frame?.drones ?? []) {
        const p = interpolate(tracks.current.get(d.id), now);
        if (!p) continue;
        const age = d.age_s == null ? null : d.age_s + (now - (frame?.receivedAt ?? now)) / 1000;
        pts.push({ id: d.id, ...p, age, alt: d.alt_m ?? null, hdg: d.heading_deg ?? null });
      }

      let project: (lat: number, lon: number) => [number, number];
      if (!fallback && mapRef.current && mapboxReady) {
        const map = mapRef.current;
        project = (lat, lon) => {
          const p = map.project([lon, lat]);
          return [p.x, p.y];
        };
      } else {
        // Fit all drones with a margin; ease the view so it never jumps.
        if (pts.length) {
          const lat0 = pts.reduce((s, p) => s + p.lat, 0) / pts.length;
          const lon0 = pts.reduce((s, p) => s + p.lon, 0) / pts.length;
          const kLat = mPerDegLat(lat0 * RAD), kLon = mPerDegLon(lat0 * RAD);
          // Zoom out to show the surroundings (260 m with a basemap), but zoom in (to no less than 120 m) so that
          // the two closest drones' markers overlap (centres >= 3.4 rem apart).
          let dmin = Infinity;
          for (let i = 0; i < pts.length; i++)
            for (let j = i + 1; j < pts.length; j++)
              dmin = Math.min(dmin, Math.hypot((pts[i].lat - pts[j].lat) * kLat, (pts[i].lon - pts[j].lon) * kLon));
          const sepSpan = Number.isFinite(dmin) ? (Math.max(dmin, 0.5) / (3.4 * fs)) * H : Infinity;
          let span = basemap ? Math.max(120, Math.min(260, sepSpan)) : 40;   // >= 120 m keeps buildings in view
          for (const p of pts) {
            span = Math.max(span, 2 * Math.abs((p.lat - lat0) * kLat) + 20,
              (2 * Math.abs((p.lon - lon0) * kLon) + 20) * (H / W));
          }
          const target = { lat0, lon0, mPerPx: span / H };
          view = view
            ? { lat0: view.lat0 + (target.lat0 - view.lat0) * 0.05, lon0: view.lon0 + (target.lon0 - view.lon0) * 0.05,
                mPerPx: view.mPerPx + (target.mPerPx - view.mPerPx) * 0.05 }
            : target;
        }
        const v = view ?? (basemap ? { lat0: basemap.anchor.lat, lon0: basemap.anchor.lon, mPerPx: 2 } : { lat0: 0, lon0: 0, mPerPx: 0.1 });
        const kLat = mPerDegLat(v.lat0 * RAD), kLon = mPerDegLon(v.lat0 * RAD);
        project = (lat, lon) => [W / 2 + ((lon - v.lon0) * kLon) / v.mPerPx, H / 2 - ((lat - v.lat0) * kLat) / v.mPerPx];
        drawGrid(ctx, W, H, v.mPerPx, root, fs, basemap ? () => {
          // the world's basemap image: centred on the anchor, size_m wide, north up
          const [ax, ay] = project(basemap.anchor.lat, basemap.anchor.lon);
          const s = basemap.size_m / v.mPerPx;
          ctx.globalAlpha = theme === 'dark' ? 0.82 : 1;
          ctx.drawImage(basemap.img, ax - s / 2, ay - s / 2, s, s);
          ctx.globalAlpha = 1;
        } : null);
      }

      // Phase 5 map preview (ground station): survey area, photo footprints, occupied cells by height.
      const mp = preview?.current;
      if (mp) {
        const kLa = mPerDegLat(mp.reference.lat * RAD), kLo = mPerDegLon(mp.reference.lat * RAD);
        const en = (e: number, n: number) => project(mp.reference.lat + n / kLa, mp.reference.lon + e / kLo);
        const poly = (pts: [number, number][]) => {
          ctx.beginPath();
          pts.forEach(([e, n], i) => { const [x, y] = en(e, n); if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y); });
          ctx.closePath();
        };
        for (const [k, fp] of mp.footprints) {
          poly(fp);
          ctx.fillStyle = droneColor(k);
          ctx.globalAlpha = 0.07;
          ctx.fill();
        }
        ctx.globalAlpha = 1;
        const [x0] = en(0, 0), [x1] = en(mp.cell_m, 0);
        const c = Math.max(1.5, Math.abs(x1 - x0));
        for (const [e, n, u] of mp.points) {
          const [x, y] = en(e, n);
          ctx.fillStyle = heightColor(u + 8);    // ENU u is ~ -8..+30 m here; ramp is 0..30 m
          ctx.fillRect(x - c / 2, y - c / 2, c, c);
        }
        if (mp.area) {
          poly(mp.area);
          ctx.setLineDash([0.5 * fs, 0.35 * fs]);
          ctx.strokeStyle = '#FFFFFF';
          ctx.lineWidth = 2;
          ctx.stroke();
          ctx.setLineDash([]);
        }
      }

      // Markers: fixed screen size whatever the zoom.
      const r = 1.05 * fs;
      ctx.font = `600 ${Math.round(1.05 * fs)}px Inter, system-ui, sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      for (const p of pts) {
        const [x, y] = project(p.lat, p.lon);
        ctx.globalAlpha = staleOpacity(p.age);
        if (p.hdg != null) {
          const a = (p.hdg * Math.PI) / 180;
          ctx.strokeStyle = '#000';
          ctx.lineWidth = 0.42 * fs;
          ctx.beginPath();
          ctx.moveTo(x + Math.sin(a) * r, y - Math.cos(a) * r);
          ctx.lineTo(x + Math.sin(a) * r * 1.75, y - Math.cos(a) * r * 1.75);
          ctx.stroke();
          ctx.strokeStyle = droneColor(p.id);
          ctx.lineWidth = 0.22 * fs;
          ctx.stroke();
        }
        ctx.beginPath();
        ctx.arc(x, y, r + 0.2 * fs, 0, Math.PI * 2);
        ctx.fillStyle = '#FFFFFF';
        ctx.fill();
        ctx.beginPath();
        ctx.arc(x, y, r + 0.08 * fs, 0, Math.PI * 2);
        ctx.fillStyle = '#000000';
        ctx.fill();
        ctx.beginPath();
        ctx.arc(x, y, r - 0.04 * fs, 0, Math.PI * 2);
        ctx.fillStyle = droneColor(p.id);
        ctx.fill();
        ctx.fillStyle = droneInk(p.id);
        ctx.fillText(String(p.id), x, y + 0.05 * fs);
        // altitude tag
        if (p.alt != null) {
          const label = `${p.alt.toFixed(1)} m`;
          ctx.font = `500 ${Math.round(0.8 * fs)}px Inter, system-ui, sans-serif`;
          const tw = ctx.measureText(label).width + 0.6 * fs;
          const ty = y + r + 0.95 * fs;
          ctx.fillStyle = cssVar(root, '--map-tag-bg');
          roundRect(ctx, x - tw / 2, ty - 0.62 * fs, tw, 1.24 * fs, 0.3 * fs);
          ctx.fill();
          ctx.fillStyle = cssVar(root, '--map-tag-text');
          ctx.fillText(label, x, ty + 0.04 * fs);
          ctx.font = `600 ${Math.round(1.05 * fs)}px Inter, system-ui, sans-serif`;
        }
        ctx.globalAlpha = 1;
      }
      if (!pts.length) {
        ctx.fillStyle = cssVar(root, '--text-muted');
        ctx.font = `500 ${Math.round(1.1 * fs)}px Inter, system-ui, sans-serif`;
        ctx.fillText('Waiting for drone positions…', W / 2, H / 2);
      }
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [latest, tracks, fallback, mapboxReady, theme, basemap, preview]);

  return (
    <div ref={wrap} className="map" aria-label="Map of drone positions">
      {!fallback && <div ref={mapDiv} className="map-base" />}
      <canvas ref={canvas} className="map-overlay" />
      <div className="map-legend" aria-label="Height colours">
        <span className="legend-title">Height</span>
        <span className="ramp" style={{ background: `linear-gradient(90deg, ${HEIGHT_STOPS.join(',')})` }} />
        <span className="legend-scale"><span>0 m</span><span>{HEIGHT_MAX_M} m</span></span>
      </div>
      {fallback && (
        <div className="map-badge" role="status">
          <span aria-hidden="true">◇</span>{' '}
          {basemap
            ? `Fallback map: no Mapbox token, simulated world "${basemap.name}" (our terrain + buildings)`
            : 'Fallback map: no Mapbox token, local grid in metres'}
        </div>
      )}
      {basemap && <div className="map-attribution">{basemap.attribution}</div>}
    </div>
  );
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
  drawBase: (() => void) | null) {
  ctx.fillStyle = cssVar(root, '--map-bg');
  ctx.fillRect(0, 0, W, H);
  if (drawBase) drawBase();
  // grid step: 1-2-5 sequence giving lines ~ 5 rem apart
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
  // scale bar (on a backing chip so it reads over imagery)
  const x0 = 1.2 * fs, y0 = H - 1.4 * fs;
  if (drawBase) {
    ctx.fillStyle = cssVar(root, '--map-tag-bg');
    roundRect(ctx, x0 - 0.6 * fs, y0 - 1.3 * fs, px + 5.6 * fs, 2.0 * fs, 0.3 * fs);
    ctx.fill();
    roundRect(ctx, W - 2.6 * fs, 0.5 * fs, 2.0 * fs, 3.2 * fs, 0.3 * fs);
    ctx.fill();
  }
  ctx.strokeStyle = cssVar(root, '--text');
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(x0, y0 - 0.4 * fs); ctx.lineTo(x0, y0); ctx.lineTo(x0 + px, y0); ctx.lineTo(x0 + px, y0 - 0.4 * fs);
  ctx.stroke();
  ctx.fillStyle = cssVar(root, '--text');
  ctx.font = `500 ${Math.round(0.85 * fs)}px Inter, system-ui, sans-serif`;
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
  ctx.fillText(`${step >= 1 ? step : step.toFixed(1)} m`, x0 + px + 0.5 * fs, y0);
  // north arrow
  const nx = W - 1.6 * fs, ny = 1.8 * fs;
  ctx.beginPath();
  ctx.moveTo(nx, ny - 0.9 * fs); ctx.lineTo(nx + 0.5 * fs, ny + 0.3 * fs); ctx.lineTo(nx - 0.5 * fs, ny + 0.3 * fs);
  ctx.closePath();
  ctx.fill();
  ctx.textAlign = 'center';
  ctx.fillText('N', nx, ny + 1.3 * fs);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
}
