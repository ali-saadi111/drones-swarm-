// README / release screenshots from a paused replay (tools/replay.sh BAG --paused --no-dashboard
// or with the dashboard): each shot seeks the bag, waits for the panels, presses keys, captures.
//   node scripts/hero.mjs OUT_DIR [--themes dark,light] [--scale 1] [--only name,name]
import { mkdirSync } from 'node:fs';
import { chromium } from 'playwright';

const a = process.argv.slice(2);
const OUT = a[0] ?? '../docs/media';
const opt = (k, d) => { const i = a.indexOf(k); return i >= 0 ? a[i + 1] : d; };
const THEMES = opt('--themes', 'dark,light').split(',');
const DSF = Number(opt('--scale', '1'));
const ONLY = opt('--only', '')?.split(',').filter(Boolean) ?? [];
mkdirSync(OUT, { recursive: true });

// name, bag position (s), keys, extra wait (s)
const SHOTS = [
  ['map', 330, [], 3],
  ['early', 150, [], 3],
  ['3d', 330, ['m'], 8],
  ['checklist', 40, ['c'], 6],
  ['debrief', 9999, ['d'], 3],
  ['help', 330, ['Shift+Slash'], 1],
  ['mission', 330, ['n'], 1],
];

const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
const waitFor = async (page, fn, s) => { for (let i = 0; i < s * 4; i++) { if (await page.evaluate(fn).catch(() => null)) return true; await page.waitForTimeout(250); } return false; };
const seek = (page, pos) => page.locator('.tl-scrub').evaluate((el, v) => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, String(v));
  el.dispatchEvent(new Event('input', { bubbles: true }));
}, pos);

for (const theme of THEMES) for (const [name, pos, keys, wait] of SHOTS) {
  if (ONLY.length && !ONLY.includes(name)) continue;
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: DSF });
  await ctx.addInitScript((t) => { localStorage.setItem('dash.theme', t); localStorage.setItem('dash.scale', '1'); }, theme);
  const page = await ctx.newPage();
  page.on('pageerror', (e) => console.log('page error:', e.message));
  await page.goto('http://localhost:3000/');
  await waitFor(page, () => document.querySelector('.tl-scrub'), 60);
  const dur = await page.evaluate(() => window.__dashReplay?.dur ?? 600);
  const p = Math.min(pos, dur - 1);
  let ok = false;
  for (let i = 0; i < 4 && !ok; i++) {
    await seek(page, p + i * 0.5);
    ok = await waitFor(page, () => document.querySelectorAll('.card').length >= 6 && (window.__dashMap?.markers ?? 0) >= 6, 12);
  }
  await page.waitForTimeout(2500);
  for (const k of keys) { await page.keyboard.press(k); await page.waitForTimeout(300); }
  await page.waitForTimeout(wait * 1000);
  const file = `${OUT}/${name}_${theme}.png`;
  await page.screenshot({ path: file });
  console.log(`${ok ? 'OK  ' : 'NODATA'} ${file}`);
  await ctx.close();
}
await browser.close();
