// Live check of the mission panel and Space against tools/phase6_demo.sh (drones in standby):
// draws a survey area, starts it, pauses / resumes and aborts it from the panel, pauses /
// resumes the simulation with Space, shows the 3D view. Prints one JSON line per step and saves
// screenshots to OUT_DIR. Exit 1 if any step fails. (fps is measured in a GPU browser instead:
// headless SwiftShader shares the CPU with the simulator.)
//   node scripts/live_mission.mjs OUT_DIR
import { chromium } from 'playwright';
const OUT = process.argv[2] ?? '/tmp';
const b = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
const p = await b.newPage({ viewport: { width: 1920, height: 1080 } });
p.setDefaultTimeout(120000);
const errors = [];
p.on('pageerror', (e) => errors.push(e.message));
let failed = 0;
const step = (name, ok, extra = {}) => { if (!ok) failed++; console.log(JSON.stringify({ step: name, ok, ...extra })); };
const mission = () => p.evaluate(() => window.__dashMission ?? null);
const agents = () => p.evaluate(() => window.__dashAgents ?? []);
const waitFor = async (fn, s) => { for (let i = 0; i < s * 2; i++) { const v = await fn(); if (v) return v; await p.waitForTimeout(500); } return null; };
const shot = (name) => p.screenshot({ path: `${OUT}/${name}.png`, timeout: 120000 }).catch((e) => console.log('screenshot', name, e.message.slice(0, 80)));

await p.goto('http://localhost:3000/');
await waitFor(async () => (await mission())?.state, 120);
step('ground station reports standby', (await mission())?.state === 'standby', { mission: await mission() });

// draw + start
await p.keyboard.press('n');
await p.locator('.mission button', { hasText: /^Draw/ }).click();
const box = await p.locator('.map').boundingBox();
await p.mouse.click(box.x + box.width * 0.2, box.y + box.height * 0.18);
await p.mouse.click(box.x + box.width * 0.82, box.y + box.height * 0.82);
await p.waitForTimeout(500);
await shot('live_1_drawn');
const startBtn = p.locator('.mission button', { hasText: 'Assign and start' });
step('area drawn, start enabled', await startBtn.isEnabled(), { size: await p.locator('.mission .mission-row .muted').first().textContent() });
await startBtn.click();
step('mission running after start', !!(await waitFor(async () => (await mission())?.state === 'running', 20)),
  { status: await p.locator('.mission .scenario-result').textContent() });
const flying = await waitFor(async () => (await agents()).filter((s) => s === 'survey').length >= 4, 240);
step('drones surveying', !!flying, { agents: await agents() });
await p.waitForTimeout(5000);
const parts = await p.evaluate(() => window.__dashMap?.partitions ?? 0);
step('per-drone partitions drawn', parts >= 3, { partitions: parts });
await shot('live_2_survey');

// mission pause / resume from the panel (landing drones keep landing)
await p.locator('.mission button', { hasText: /^Pause$/ }).click();
const paused = await waitFor(async () => { const a = await agents(); return a.includes('paused') && a.every((s) => ['paused', 'landing', 'landed', 'failed'].includes(s)); }, 20);
step('mission pause: flying drones hold', !!paused, { agents: await agents(), state: (await mission())?.state });
await p.waitForTimeout(3000);
await shot('live_3_paused');
await p.locator('.mission button', { hasText: /^Resume$/ }).click();
step('mission resume', !!(await waitFor(async () => !(await agents()).includes('paused'), 20)), { agents: await agents(), state: (await mission())?.state });
await p.waitForTimeout(5000);

// abort (with confirm)
await p.locator('.mission button', { hasText: /^Abort/ }).click();
await p.locator('.mission button.danger', { hasText: /abort/i }).last().click();
const aborted = await waitFor(async () => (await mission())?.state === 'aborted', 20);
const ret = await waitFor(async () => (await agents()).every((s) => ['return', 'landing', 'landed', 'failed'].includes(s)), 30);
step('abort: every drone returns', !!aborted && !!ret, { agents: await agents(), state: (await mission())?.state });
await shot('live_4_abort');
await p.keyboard.press('Escape');

// Space: whole simulation pause (D-037); a focused button is not pressed, the page doesn't scroll
await p.keyboard.press('s');
await p.locator('.scenario button', { hasText: 'Close' }).focus();
await p.keyboard.press('Space');
const simPaused = await waitFor(() => p.evaluate(() => window.__dashSim?.paused === true), 10);
const t1 = await p.evaluate(() => window.__dashSimT);
await p.waitForTimeout(4000);
const t2 = await p.evaluate(() => window.__dashSimT);
const panelOpen = await p.locator('.scenario').count();
step('Space pauses the sim: sim time stops, no scroll, focused button not pressed',
  !!simPaused && t1 === t2 && panelOpen === 1 && (await p.evaluate(() => window.scrollY)) === 0, { t1, t2, panelOpen });
await shot('live_5_simpaused');
await p.keyboard.press('Space');
const simRun = await waitFor(() => p.evaluate(() => window.__dashSim?.paused === false), 10);
await p.waitForTimeout(3000);
step('Space resumes: sim time moves', !!simRun && (await p.evaluate(() => window.__dashSimT)) > t2);
await p.keyboard.press('Escape');

await p.keyboard.press('m');
await p.waitForTimeout(4000);
step('3D view while flying', (await p.evaluate(() => window.__dash3dDrones)) === 6, { d3: await p.evaluate(() => window.__dash3d) });
await shot('live_6_3d');
await p.keyboard.press('m');
step('no page errors', errors.length === 0, { errors: errors.slice(0, 3) });
await b.close();
process.exit(failed ? 1 : 0);
