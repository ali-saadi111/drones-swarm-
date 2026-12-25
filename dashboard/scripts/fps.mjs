// Dashboard frame rate in headless Chromium (inside WSL) at 1920x1080 while the sim runs.
// Reads the map's requestAnimationFrame timings (window.__dashFrameTimes).
//   node scripts/fps.mjs [seconds] [url]
import { chromium } from 'playwright';

const S = Number(process.argv[2] ?? 20);
const url = process.argv[3] ?? 'http://localhost:3000/';
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
await page.goto(url, { waitUntil: 'networkidle' });
await page.waitForSelector('.dcard', { timeout: 30000 });
await page.waitForTimeout(3000);
await page.evaluate(() => { window.__dashFrameTimes = []; });
await page.waitForTimeout(S * 1000);
const r = await page.evaluate(() => {
  const t = window.__dashFrameTimes.slice(1).sort((a, b) => a - b);
  const mean = t.reduce((s, x) => s + x, 0) / t.length;
  return { frames: t.length, fps_mean: +(1000 / mean).toFixed(1), frame_ms_p50: +t[Math.floor(t.length * 0.5)].toFixed(1),
    frame_ms_p95: +t[Math.floor(t.length * 0.95)].toFixed(1), frame_ms_max: +t[t.length - 1].toFixed(1),
    cards: document.querySelectorAll('.dcard').length };
});
const ua = await page.evaluate(() => navigator.userAgent);
await browser.close();
console.log('FPS ' + JSON.stringify({ ...r, seconds: S, browser: ua.match(/(Headless)?Chrome\/[\d.]+/)?.[0] }));
