// Record the dashboard from a replay for the demo video: headless Chromium, back-to-back page
// screenshots with wall timestamps (the CDP screencast stalled for seconds at a time under
// software GL), the replay's position sampled alongside, keys and replay rate driven by the
// replay position. No desktop capture. Needs tools/replay.sh BAG
// --paused (the dashboard on :3000) and ROS 2 sourced for `ros2 topic pub`.
//   node tools/video/capture.mjs OUT_DIR
// Writes OUT_DIR/frames/NNNNNN.jpg, OUT_DIR/frames.json [{f, t}], OUT_DIR/pos.json [{t, pos}].
import { mkdirSync, writeFileSync } from 'node:fs';
import { execFile } from 'node:child_process';
import { createRequire } from 'node:module';
const require = createRequire(new URL('../../dashboard/package.json', import.meta.url));
const { chromium } = require('playwright');

const OUT = process.argv[2] ?? 'logs/video/capture';
mkdirSync(`${OUT}/frames`, { recursive: true });

// replay position (s) -> what to do once it is reached
const PLAN = [
  [12, { keys: ['c'] }],                // pre-flight checklist, once telemetry flows (all 11 pass by ~17 s)
  [21, { keys: ['Escape'] }],
  [22, { rate: 1.75 }],
  [27, { rate: 1.1 }],
  [95, { keys: ['3'] }],                // camera + ring on drone 3 before its battery fails
  [98, { rate: 0.55 }],
  [116, { rate: 5.5 }],
  [140, { keys: ['m'] }],               // 3D view
  [240, { keys: ['m'] }],
  [420, { rate: 2 }],
];
const START_RATE = 0.7;

// same DDS settings as tools/replay.sh (domain 42, localhost only)
const ROS_ENV = { ...process.env, ROS_DOMAIN_ID: '42', ROS_AUTOMATIC_DISCOVERY_RANGE: 'LOCALHOST',
  FASTRTPS_DEFAULT_PROFILES_FILE: new URL('../../config/fastdds_localhost.xml', import.meta.url).pathname };
const rosPub = (obj) => new Promise((res) => execFile('bash', ['-c',
  'source /opt/ros/jazzy/setup.bash && ros2 topic pub --once -w 1 /replay/control std_msgs/msg/String "$1" >/dev/null 2>&1',
  'pub', `{data: '${JSON.stringify(obj)}'}`], { env: ROS_ENV, timeout: 20000 }, () => res()));

// '--use-angle=swiftshader' made the playing page take seconds per screenshot; this keeps ~20/s
const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=gl', '--enable-gpu', '--ignore-gpu-blocklist'] });
const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
await ctx.addInitScript(() => { localStorage.setItem('dash.theme', 'dark'); localStorage.setItem('dash.scale', '1'); localStorage.setItem('dash.basemapLabel', 'neutral'); });
const page = await ctx.newPage();
page.on('pageerror', (e) => console.log('page error:', e.message));
await page.goto('http://localhost:3000/');
const waitFor = async (fn, s) => { for (let i = 0; i < s * 4; i++) { if (await page.evaluate(fn).catch(() => null)) return true; await page.waitForTimeout(250); } return false; };
await waitFor(() => document.querySelector('.tl-scrub') && window.__dashReplay, 60);
const dur = await page.evaluate(() => window.__dashReplay.dur);
console.log('bag duration', dur);

// start from the beginning, paused, at the start rate; let the panels fill
await rosPub({ cmd: 'pause', rate: START_RATE });
await rosPub({ cmd: 'seek', pos: 0 });
await page.waitForTimeout(4000);

const frames = [], pos = [];
let n = 0;
const sample = async () => {
  const r = await page.evaluate(() => ({ pos: window.__dashReplay?.pos ?? 0, t: Date.now() / 1000 }));
  if (!pos.length || r.pos !== pos.at(-1).pos) pos.push(r);
  return r;
};
await rosPub({ cmd: 'play', rate: START_RATE });
let step = 0, endAt = null, lastPlay = Date.now();
while (true) {
  const r = await sample();
  while (step < PLAN.length && r.pos >= PLAN[step][0]) {
    const a = PLAN[step][1];
    for (const k of a.keys ?? []) await page.keyboard.press(k);
    if (a.rate) rosPub({ cmd: 'play', rate: a.rate });
    console.log(`pos ${r.pos.toFixed(1)}: ${JSON.stringify(a)}`);
    step++;
  }
  // a lost play command (ros2 topic pub can miss the subscriber): ask again while still at the start
  if (endAt == null && r.pos < 1 && Date.now() - lastPlay > 6000) { lastPlay = Date.now(); rosPub({ cmd: 'play', rate: START_RATE }); console.log('play again'); }
  if (endAt == null && r.pos >= dur - 0.5) { endAt = Date.now(); console.log('end of bag'); }
  // the debrief opens by itself when every drone is down; make sure it is there at the end
  if (endAt != null && Date.now() - endAt > 1500 && !(await page.locator('.debrief').count())) { await page.keyboard.press('d'); }
  if (endAt != null && Date.now() - endAt > 8000) break;
  const t0 = Date.now() / 1000;
  const buf = await page.screenshot({ type: 'jpeg', quality: 90 });
  const f = String(n++).padStart(6, '0');
  writeFileSync(`${OUT}/frames/${f}.jpg`, buf);
  frames.push({ f, t: (t0 + Date.now() / 1000) / 2 });
}
writeFileSync(`${OUT}/frames.json`, JSON.stringify(frames));
writeFileSync(`${OUT}/pos.json`, JSON.stringify(pos));
// a lossless still of the debrief with the whole run's figures (for the README)
await page.screenshot({ path: `${OUT}/debrief.png`, timeout: 60000 }).catch((e) => console.log('debrief still failed:', e.message));
console.log(`frames ${frames.length}, pos samples ${pos.length}, wall ${(frames.at(-1).t - frames[0].t).toFixed(0)} s`);
await browser.close();
