// Quick look: open the dashboard, optionally press keys / seek the replay, screenshot.
//   node scripts/look.mjs OUT.png [--size 1920x1080] [--keys "m p"] [--wait 8] [--seek 300] [--url /]
import { chromium } from 'playwright';
const a = process.argv.slice(2);
const opt = (k, d) => { const i = a.indexOf(k); return i >= 0 ? a[i + 1] : d; };
const [w, h] = opt('--size', '1920x1080').split('x').map(Number);
const b = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
const p = await b.newPage({ viewport: { width: w, height: h } });
p.on('console', (m) => { if (m.type() === 'error') console.log('console error:', m.text()); });
p.on('pageerror', (e) => console.log('page error:', e.message));
await p.goto('http://localhost:3000' + opt('--url', '/'));
if (opt('--theme')) await p.evaluate((t) => { localStorage.setItem('dash.theme', t); }, opt('--theme')).then(() => p.reload());
await p.waitForTimeout(3000);
const seek = opt('--seek');
if (seek) {
  await p.evaluate(() => 0);
  // drag the scrubber input to the position (fires the same onChange as a user)
  await p.locator('.tl-scrub').evaluate((el, v) => {
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    set.call(el, v); el.dispatchEvent(new Event('input', { bubbles: true }));
  }, seek);
}
for (const k of (opt('--keys', '') || '').split(' ').filter(Boolean)) { await p.keyboard.press(k); await p.waitForTimeout(400); }
await p.waitForTimeout(Number(opt('--wait', '6')) * 1000);
await p.screenshot({ path: a[0] });
console.log(JSON.stringify(await p.evaluate(() => ({ map: window.__dashMap, fps: window.__dashFps, d3: window.__dash3d, d3n: window.__dash3dDrones }))));
await b.close();
