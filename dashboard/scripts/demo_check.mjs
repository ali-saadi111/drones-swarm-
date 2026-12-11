// Watches one ./demo.sh run in the dashboard, exactly as the audience sees it (http://localhost:3000/?demo=1,
// 1920x1080, presenter mode), and records when each of the seven beats of the brief (section 11)
// shows on screen, with a screenshot per beat. Started by tools/demo_check.sh next to ./demo.sh.
//   node scripts/demo_check.mjs OUT_DIR [MAX_S]      -> OUT_DIR/beats.json, OUT_DIR/beat_N_*.png
// A beat counts only from what the page shows (text, overlays, the map's own counters), never
// from logs; the logs are checked separately by tools/demo_check.sh.
import { chromium } from 'playwright';
import { writeFileSync } from 'node:fs';
const OUT = process.argv[2] ?? '/tmp';
const MAX_S = Number(process.argv[3] ?? 900);
const b = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
const p = await b.newPage({ viewport: { width: 1920, height: 1080 } });
p.setDefaultTimeout(60000);
// every critical banner the page shows, the moment it appears (a banner stays up at most 12 s,
// longer than one pass of the loop below can take with screenshots on a CPU renderer)
await p.addInitScript(() => {
  window.__bannerLog = [];
  const look = () => {
    const t = document.querySelector('.banner .banner-text')?.textContent ?? null;
    const last = window.__bannerLog.at(-1);
    if (t && (!last || last.text !== t || Date.now() - last.wall > 15000))
      window.__bannerLog.push({ text: t, sim_t: window.__dashSimT ?? null, wall: Date.now() });
  };
  document.addEventListener('DOMContentLoaded', () =>
    new MutationObserver(look).observe(document.body, { childList: true, subtree: true, characterData: true }));
});
const errors = [];
p.on('pageerror', (e) => errors.push(e.message));
const t0 = Date.now();
const el = () => Math.round((Date.now() - t0) / 1000);
const beats = {};
const shot = (name) => p.screenshot({ path: `${OUT}/${name}.png`, timeout: 120000 }).catch((e) => console.log('screenshot', name, e.message.slice(0, 80)));
const mark = async (n, name, detail) => {
  if (beats[n]) return;
  beats[n] = { beat: name, wall_s: el(), sim_t: await p.evaluate(() => window.__dashSimT ?? null), ...detail };
  console.log(JSON.stringify({ beat: n, ...beats[n] }));
  await shot(`beat_${n}_${name.replace(/\W+/g, '_')}`);
};
const text = (sel) => p.locator(sel).first().textContent({ timeout: 1000 }).catch(() => null);

for (let i = 0; i < 120; i++) {
  try { await p.goto('http://localhost:3000/?demo=1', { timeout: 10000 }); break; } catch { await p.waitForTimeout(1000); }
}
let maxTilt = 0, tiltBefore = 0, windSeen = new Set(), cellsFirst = null, partsBefore = null, partsAfter = null;
while (el() < MAX_S) {
  const agents = await p.evaluate(() => window.__dashAgents ?? []);
  const presenter = await p.evaluate(() => document.querySelector('main')?.classList.contains('presenter') ?? false);
  // 1: the checklist runs and every check passes while the drones still wait on the ground
  const summary = await text('.checklist .check-summary');
  if (summary && /All \d+ checks passed/.test(summary) && !beats[1])
    await mark(1, 'checklist all ready', { summary, presenter, agents, on_ground: agents.every((s) => s === 'standby' || s === 'boot' || s === 'arming') });
  // 2: six drones climb together
  if (agents.filter((s) => s === 'climb' || s === 'transit' || s === 'survey').length >= 6 && !beats[2]) {
    await p.waitForTimeout(6000);
    await mark(2, 'six drones take off', { agents: await p.evaluate(() => window.__dashAgents) });
  }
  // 3: the survey area from the scenario file is on the map, 4: the swarm splits it and maps
  const mission = await p.evaluate(() => window.__dashMission ?? null);
  const area = await p.evaluate(() => window.__dashArea ?? null);
  const map = await p.evaluate(() => window.__dashMap ?? null);
  if (area && beats[2] && !beats[3]) await mark(3, 'survey area loaded', { area, mission: mission?.name, state: mission?.state });
  const cellsTxt = (await p.locator('.map').first().textContent().catch(() => '')) ?? '';
  const cells = Number((cellsTxt.match(/Map ([\d,]+) cells/) ?? [])[1]?.replace(/,/g, '') ?? 0);
  if (cells && cellsFirst == null) cellsFirst = cells;
  // the six lanes are on the map, the map is growing and the first drones are on their lanes
  if ((map?.partitions ?? 0) >= 6 && agents.includes('survey') && cells > (cellsFirst ?? 0) + 5000 && !beats[4]) {
    partsBefore = map?.partitions ?? null;
    await mark(4, 'swarm splits area, map grows', { agents, map_cells: cells, map_cells_first: cellsFirst, partitions: partsBefore });
  }
  // 5: wind indicator changes, cards show the drones leaning
  const wind = await text('.map-wind');
  if (wind) windSeen.add(wind.trim());
  const tilts = (await p.locator('.card .rows dd').allTextContents().catch(() => [])).map((s) => Number((s.match(/tilt (\d+)°/) ?? [])[1] ?? -1)).filter((v) => v >= 0);
  if (tilts.length) { maxTilt = Math.max(maxTilt, ...tilts); if (!beats[5]) tiltBefore = Math.max(tiltBefore, ...tilts); }
  const windMs = Number(((wind ?? '').match(/([\d.]+) m\/s/) ?? [])[1] ?? 0);
  if (windSeen.size >= 2 && windMs >= 4 && tilts.length && !beats[5])
    await mark(5, 'wind picks up, drones lean', { wind: [...windSeen], wind_ms: windMs, tilts, tilt_before_max: tiltBefore });
  // 6: drone 3 critical battery -> banner, PX4 lands it, lanes re-allocated
  const seen = (await p.evaluate(() => window.__bannerLog ?? [])).find((x) => /Drone 3/.test(x.text) && /critical/i.test(x.text));
  if (seen && !beats[6]) {
    const onScreen = await text('.banner .banner-text');
    await mark(6, 'drone 3 critical, banner', { banner: seen.text, banner_sim_t: seen.sim_t, banner_wall_s: Math.round((seen.wall - t0) / 1000),
      still_on_screen: onScreen === seen.text, agents });
    beats[6].sim_t = seen.sim_t ?? beats[6].sim_t;   // when it appeared, not when this loop saw it
    await p.waitForTimeout(8000);
    partsAfter = (await p.evaluate(() => window.__dashMap ?? null))?.partitions ?? null;
    beats[6].after_8s = { agents: await p.evaluate(() => window.__dashAgents), events: (await text('.eventlog'))?.slice(0, 400), partitions: partsAfter };
    await shot('beat_6b_after_reallocation');
  }
  // 7: mission over, debrief on screen
  if (await p.locator('.debrief').count() && !beats[7]) {
    await mark(7, 'debrief', { debrief: (await text('.debrief'))?.slice(0, 600), agents });
    break;
  }
  await p.waitForTimeout(1000);
}
const res = { beats, banners: await p.evaluate(() => window.__bannerLog ?? []).catch(() => []), max_tilt_deg: maxTilt, wind_texts: [...windSeen], page_errors: errors, all_7: Object.keys(beats).length === 7 };
writeFileSync(`${OUT}/beats.json`, JSON.stringify(res, null, 1));
console.log('DEMO_CHECK ' + JSON.stringify({ all_7: res.all_7, beats: Object.fromEntries(Object.entries(beats).map(([k, v]) => [k, v.wall_s])), max_tilt_deg: maxTilt, errors: errors.length }));
await b.close();
process.exit(res.all_7 ? 0 : 1);
