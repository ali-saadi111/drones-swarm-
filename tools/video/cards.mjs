// Title card, end card and caption overlays for the demo video, in the dashboard's own tokens
// (dark theme, Inter + IBM Plex Mono from dashboard/node_modules). Captions are transparent PNGs.
//   node tools/video/cards.mjs OUT_DIR
import { mkdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
const require = createRequire(new URL('../../dashboard/package.json', import.meta.url));
const { chromium } = require('playwright');

const REPO = fileURLToPath(new URL('../../', import.meta.url));
const OUT = process.argv[2] ?? 'logs/video/cards';
mkdirSync(OUT, { recursive: true });
// fonts inlined: a page made with setContent may not load file:// URLs
const fs = (p) => `data:font/woff2;base64,${readFileSync(`${REPO}dashboard/node_modules/@fontsource/${p}`).toString('base64')}`;
const GZ = `data:image/png;base64,${readFileSync(`${REPO}docs/screenshots/phase3/gz_full_overview_from_south.png`).toString('base64')}`;
const MARK = `<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M16 2.5 27.7 9.25v13.5L16 29.5 4.3 22.75V9.25Z" fill="none" stroke="currentColor" stroke-width="1.6"/>${[[16, 8.5], [22.5, 12.25], [22.5, 19.75], [16, 23.5], [9.5, 19.75], [9.5, 12.25]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="1.9" fill="currentColor"/>`).join('')}<circle cx="16" cy="16" r="2.4" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>`;

const BASE = `
@font-face { font-family: Inter; font-weight: 400; src: url(${fs('inter/files/inter-latin-400-normal.woff2')}); }
@font-face { font-family: Inter; font-weight: 500; src: url(${fs('inter/files/inter-latin-500-normal.woff2')}); }
@font-face { font-family: Inter; font-weight: 600; src: url(${fs('inter/files/inter-latin-600-normal.woff2')}); }
@font-face { font-family: Inter; font-weight: 700; src: url(${fs('inter/files/inter-latin-700-normal.woff2')}); }
@font-face { font-family: 'IBM Plex Mono'; font-weight: 500; src: url(${fs('ibm-plex-mono/files/ibm-plex-mono-latin-500-normal.woff2')}); }
@font-face { font-family: 'IBM Plex Mono'; font-weight: 600; src: url(${fs('ibm-plex-mono/files/ibm-plex-mono-latin-600-normal.woff2')}); }
:root { --bg:#07090d; --surface:#0e131a; --surface-2:#151c25; --border:#5a6a7e; --hair:#232d3a; --text:#eef2f6; --muted:#a5b1bf; --accent:#9fb0ff; --ok:#5ee08f; }
* { box-sizing: border-box; margin: 0; }
html, body { width: 1920px; height: 1080px; font-family: Inter, sans-serif; color: var(--text); -webkit-font-smoothing: antialiased; }
.mono { font-family: 'IBM Plex Mono', monospace; }
.kicker { font-size: 22px; font-weight: 600; letter-spacing: .14em; text-transform: uppercase; color: var(--muted); }
.mark { width: 84px; height: 84px; color: var(--accent); }
`;

const title = `<style>${BASE}
body { background: var(--bg); display: grid; grid-template-columns: 820px 1fr; gap: 72px; padding: 120px 110px; align-items: center; }
.l { display: flex; flex-direction: column; gap: 34px; }
.brand { display: flex; align-items: center; gap: 26px; }
h1 { font-size: 104px; font-weight: 700; letter-spacing: -.035em; line-height: 1; }
p.lead { font-size: 40px; line-height: 1.3; font-weight: 500; color: var(--text); max-width: 760px; }
.chips { display: flex; flex-wrap: wrap; gap: 12px; }
.chips span { font-size: 22px; font-weight: 500; padding: 8px 16px; border: 1px solid var(--border); border-radius: 999px; color: var(--muted); }
figure { border: 1px solid var(--border); border-radius: 20px; overflow: hidden; background: #cfe0f0; }
figure img { display: block; width: 100%; }
figcaption { background: var(--surface); color: var(--muted); font-size: 20px; padding: 14px 20px; border-top: 1px solid var(--border); }
</style>
<div class="l">
  <div class="kicker">Drone swarm digital twin</div>
  <div class="brand"><div class="mark">${MARK}</div><h1>swarmsim</h1></div>
  <p class="lead">Six PX4 quadcopters survey a Swiss town on their own, while a ground station watches every step.</p>
  <div class="chips"><span>PX4 SITL v1.18</span><span>ROS 2 Jazzy</span><span>Gazebo Harmonic</span><span>uXRCE-DDS</span><span>Next.js</span></div>
</div>
<figure><img src="${GZ}"><figcaption>Langnau im Emmental, Switzerland: real terrain, imagery and buildings in Gazebo</figcaption></figure>`;

const end = `<style>${BASE}
body { background: var(--bg); display: flex; flex-direction: column; justify-content: center; padding: 0 140px; gap: 56px; }
.brand { display: flex; align-items: center; gap: 24px; }
h1 { font-size: 76px; font-weight: 700; letter-spacing: -.03em; }
.figs { display: grid; grid-template-columns: repeat(4, 1fr); gap: 20px; }
.fig { border: 1px solid var(--border); border-radius: 18px; background: var(--surface-2); padding: 28px 30px 30px; display: flex; flex-direction: column; gap: 14px; }
.fig b { font-family: 'IBM Plex Mono', monospace; font-weight: 600; font-size: 64px; letter-spacing: -.03em; line-height: 1; }
.fig b small { font-family: Inter; font-size: 28px; font-weight: 500; color: var(--muted); margin-left: 6px; }
.fig span { font-size: 22px; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
.url { font-family: 'IBM Plex Mono', monospace; font-weight: 500; font-size: 40px; color: var(--accent); }
.credit { font-size: 20px; color: var(--muted); }
</style>
<div class="brand"><div class="mark">${MARK}</div><h1>swarmsim</h1></div>
<div class="figs">
  <div class="fig"><span>Coverage</span><b>100<small>%</small></b></div>
  <div class="fig"><span>Collisions</span><b>0</b></div>
  <div class="fig"><span>Batch runs passed</span><b>19<small>/ 19</small></b></div>
  <div class="fig"><span>Re-allocation</span><b>0.5<small>s</small></b></div>
</div>
<div class="url">github.com/ali-saadi111/drones-swarm-</div>
<div class="credit">Terrain, imagery and buildings © swisstopo · Roads, trees and power lines © OpenStreetMap contributors (ODbL)</div>`;

export const CAPTIONS = [
  ['01', 'Pre-flight checklist', 'Eleven checks on live telemetry before anything takes off'],
  ['02', 'Take-off', 'Six PX4 quadcopters climb together to layered transit heights'],
  ['03', 'Divide and survey', 'The area is split into six lanes; the shared map grows as they fly'],
  ['04', 'Wind rises', 'Gusts up to 6 m/s; the drones lean into it and hold their lanes'],
  ['05', 'Drone 3: battery critical', 'PX4 lands it, and its lanes go to the others in half a second'],
  ['06', '3D view', 'The merged map from every drone, coloured by height'],
  ['07', 'Debrief', 'Full coverage, five of six home, closest pair over 8 m'],
];
const caption = ([n, h, s]) => `<style>${BASE}
html, body { background: transparent; }
.cap { position: absolute; left: 50%; bottom: 36px; transform: translateX(-50%); display: flex; align-items: center; gap: 22px;
  background: rgba(7, 9, 13, .94); border: 1px solid var(--border); border-radius: 18px; padding: 20px 30px 20px 22px; white-space: nowrap;
  box-shadow: 0 18px 40px rgba(0,0,0,.45); }
.n { font-family: 'IBM Plex Mono', monospace; font-weight: 600; font-size: 24px; color: #07090d; background: var(--accent); border-radius: 10px; padding: 8px 12px; }
h2 { font-size: 34px; font-weight: 700; letter-spacing: -.01em; }
p { font-size: 28px; color: var(--muted); font-weight: 500; }
.sep { width: 1px; align-self: stretch; background: var(--hair); }
</style><div class="cap"><span class="n">${n}</span><h2>${h}</h2><span class="sep"></span><p>${s}</p></div>`;

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
const shot = async (html, file, transparent = false) => {
  await page.setContent(`<!doctype html><html><head><meta charset="utf-8"></head><body>${html}</body></html>`, { waitUntil: 'load' });
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: file, omitBackground: transparent });
  console.log(file);
};
await shot(title, `${OUT}/title.png`);
await shot(end, `${OUT}/end.png`);
for (const c of CAPTIONS) await shot(caption(c), `${OUT}/cap_${c[0]}.png`, true);
await browser.close();
