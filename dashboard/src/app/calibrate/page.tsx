'use client';
// /calibrate: what to look at on the projector before a demo (docs/PROJECTOR_CHECK.md). Safe-area
// frame, grey steps, the six drone colours and three status colours, the presenter text sizes,
// a 1 px sharpness pattern, and the resolution the browser reports. T switches theme here too.
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { DRONE_COLORS, DRONE_INK, HEIGHT_STOPS } from '@/lib/design';

export default function Calibrate() {
  const [res, setRes] = useState('');
  useEffect(() => {
    const upd = () => setRes(`${window.innerWidth} × ${window.innerHeight} CSS px · device pixel ratio ${window.devicePixelRatio}`);
    upd();
    window.addEventListener('resize', upd);
    const key = (e: KeyboardEvent) => {
      if (e.key === 't' || e.key === 'T') {
        const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
        document.documentElement.dataset.theme = next;
        localStorage.setItem('dash.theme', next);
      } else if (e.key === 'f' || e.key === 'F') document.documentElement.requestFullscreen?.().catch(() => undefined);
    };
    window.addEventListener('keydown', key);
    return () => { window.removeEventListener('resize', upd); window.removeEventListener('keydown', key); };
  }, []);
  return (
    <main className="calibrate">
      <div className="cal-safe" aria-hidden="true"><span>4 % safe area: this dashed frame must be fully visible on all four sides</span></div>
      <header className="cal-head">
        <h1>Projector check</h1>
        <span className="muted">{res}</span>
        <span className="muted">T theme · F full screen · <Link href="/">back to the dashboard</Link></span>
      </header>
      <section className="cal-grid">
        <div>
          <h2>1 · Grey steps (0 – 100 %)</h2>
          <div className="cal-steps">
            {Array.from({ length: 11 }, (_, i) => {
              const v = Math.round((i / 10) * 255);
              return <span key={i} style={{ background: `rgb(${v},${v},${v})`, color: i < 6 ? '#fff' : '#000' }}>{i * 10}</span>;
            })}
          </div>
          <p>All 11 must look different. Darkest merge: switch to the light theme (T). Brightest merge: lower projector brightness / contrast.</p>
        </div>
        <div>
          <h2>2 · Drone colours</h2>
          <div className="cal-swatches">
            {DRONE_COLORS.map((c, i) => <span key={c} style={{ background: c, color: DRONE_INK[i] }}>{i + 1}</span>)}
          </div>
          <p>Six different colours. If 2 and 5 (blues) or 1 and 4 (orange, yellow) look alike, use the numbers; turn off the projector&apos;s colour &quot;vivid&quot; mode.</p>
        </div>
        <div>
          <h2>3 · Status colours</h2>
          <p className="cal-status"><span className="status-ok">✓ OK</span><span className="status-caution">▲ Caution</span><span className="status-critical">■ Critical</span><span className="status-info">● Info</span></p>
          <div className="cal-banner">■ Critical banner text</div>
          <p>Each needs its icon to read; colour alone is never the only signal.</p>
        </div>
        <div>
          <h2>4 · Height ramp</h2>
          <div className="cal-ramp" style={{ background: `linear-gradient(90deg, ${HEIGHT_STOPS.join(',')})` }} />
          <p>Even steps from blue to near white, no band. Banding: projector gamma / dynamic contrast off.</p>
        </div>
        <div>
          <h2>5 · Text sizes (presenter mode)</h2>
          <p className="cal-t20">20 px at 1080p: the smallest text in presenter mode. Readable from the back row?</p>
          <p className="cal-t48">48 px: 87 % · 12:40</p>
          <p>Too small from the back: P (presenter) and + until it is.</p>
        </div>
        <div>
          <h2>6 · Sharpness</h2>
          <div className="cal-lines" />
          <p>Lines 1 px apart, no moiré or colour fringes. Blurry: focus. Fringes: keystone off / native resolution (1920 × 1080).</p>
        </div>
      </section>
    </main>
  );
}
