// Phase 6 dashboard verification against a recorded run (tools/replay.sh BAG --paused must be
// running). Build-failing checks (exit 1 on any failure):
//   per view × 1920x1080 / 1280x720 × dark / light × normal / presenter:
//     axe color-contrast (WCAG AA), no scrollbars / page overflow, every [data-essential] inside
//     the 4 % safe area, presenter: no visible text under 20 px at 1080p (scaled) and key figures
//     ≥ 48 px, no infinite or flashing animation;
//   features: map (markers, trails, paths, partitions, footprints, cells, wind, interpolation),
//     3D (points, drones, antialias, point size follows +/-), cards, camera (aspect, ≤ 2x,
//     overlay, no signal / stalled / paused / offline), event log, timeline + scrubbing, mission
//     and scenario panels, checklist (not animated before it ran), debrief (≤ 6 figures),
//     presenter (cursor hides after 3 s, banner ≥ 8 s, card + timeline marker at the same
//     moment), shortcuts (1-9 F M T + - ? N S C D, ignored while typing, Space neither scrolls
//     nor presses a focused button), offline / stale states, /calibrate.
// Screenshots: OUT/dashboard_{W}x{H}_{theme}_{normal|presenter}.png (map view) and
// OUT/views/{view}_{W}x{H}_{theme}_{mode}.jpg.
//   node scripts/verify.mjs [OUT] [--quick]      (--quick: 1920x1080 dark only)
import { mkdirSync, writeFileSync } from 'node:fs';
import { chromium } from 'playwright';
import AxeBuilder from '@axe-core/playwright';

const OUT = process.argv[2] && !process.argv[2].startsWith('--') ? process.argv[2] : '../docs/screenshots/phase6';
const QUICK = process.argv.includes('--quick');
const URL = 'http://localhost:3000';
mkdirSync(`${OUT}/views`, { recursive: true });
const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
const results = [];
const check = (name, ok, detail = {}) => {
  results.push({ name, ok: !!ok, ...detail });
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${Object.keys(detail).length ? ' ' + JSON.stringify(detail).slice(0, 300) : ''}`);
};

async function open({ w = 1920, h = 1080, theme = 'dark', ws } = {}) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
  await ctx.addInitScript((t) => { localStorage.setItem('dash.theme', t); localStorage.setItem('dash.scale', '1'); }, theme);
  const page = await ctx.newPage();
  page.setDefaultTimeout(60000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  if (ws) await page.routeWebSocket(/:8765/, ws);
  await page.goto(URL + '/');
  return { ctx, page, errors };
}
const seek = async (page, pos) => {
  await page.locator('.tl-scrub').evaluate((el, v) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, String(v));
    el.dispatchEvent(new Event('input', { bubbles: true }));
  }, pos);
};
// a paused replay sends nothing to a new client: seek re-sends the state at that position
// (re-sent once; if this client had not subscribed yet, seek again, then play a moment and pause)
const prime = async (page, pos) => {
  await waitFor(page, () => document.querySelector('.tl-scrub'), 60);
  const have = () => document.querySelectorAll('.card').length >= 6 && (window.__dashMap?.markers ?? 0) >= 6;
  let ok = false;
  for (let i = 0; i < 3 && !ok; i++) {
    await seek(page, pos + i * 0.5);
    ok = !!(await waitFor(page, have, 15));
  }
  if (!ok) {
    await page.locator('.tl-play').click();
    ok = !!(await waitFor(page, have, 20));
    if (await page.evaluate(() => window.__dashReplay?.playing)) await page.locator('.tl-play').click();
  }
  await page.waitForTimeout(2500);
  return ok;
};
const ensurePlay = async (page) => { if (!(await page.evaluate(() => window.__dashReplay?.playing))) await page.locator('.tl-play').click(); };
const waitFor = async (page, fn, s, arg) => { for (let i = 0; i < s * 4; i++) { const v = await page.evaluate(fn, arg).catch(() => null); if (v) return v; await page.waitForTimeout(250); } return null; };

// ---- layout checks used for every view ----
async function layoutChecks(page, label, { presenter, w, h }) {
  const r = await page.evaluate(({ presenter, w, h }) => {
    const out = { scroll: [], small: [], keySmall: [], unsafe: [], anim: [] };
    const d = document.documentElement;
    if (d.scrollWidth > d.clientWidth + 1 || d.scrollHeight > d.clientHeight + 1) out.scroll.push(`page ${d.scrollWidth}x${d.scrollHeight}`);
    const visible = (el) => {
      const s = getComputedStyle(el); const b = el.getBoundingClientRect();
      return s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0 && b.width > 0 && b.height > 0 && b.bottom > 0 && b.right > 0 && b.top < h && b.left < w;
    };
    for (const el of document.querySelectorAll('body *')) {
      const s = getComputedStyle(el);
      if (/(auto|scroll)/.test(s.overflowX + s.overflowY) && (el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1) && visible(el))
        out.scroll.push(`${el.tagName.toLowerCase()}.${el.className}`.slice(0, 60));
      const text = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
      if (presenter && text && visible(el) && !el.closest('[aria-hidden="true"]') && !el.closest('.overlay.help')) {
        const fs = parseFloat(s.fontSize);
        if (fs > 0 && fs < (20 * h) / 1080 - 0.6) out.small.push(`${el.className || el.tagName}:${fs.toFixed(1)}:${el.textContent.trim().slice(0, 20)}`);
      }
    }
    if (presenter) for (const el of document.querySelectorAll('.key-figure, .card .value')) {
      if (!visible(el)) continue;
      const fs = parseFloat(getComputedStyle(el).fontSize);
      if (fs < (48 * h) / 1080 - 0.6) out.keySmall.push(`${el.className}:${fs.toFixed(1)}`);
    }
    const mx = w * 0.04, my = h * 0.04;
    for (const el of document.querySelectorAll('[data-essential]')) {
      if (!visible(el)) continue;
      const b = el.getBoundingClientRect();
      if (b.left < mx - 1 || b.top < my - 1 || b.right > w - mx + 1 || b.bottom > h - my + 1)
        out.unsafe.push(`${el.className}:${b.left.toFixed(0)},${b.top.toFixed(0)},${b.right.toFixed(0)},${b.bottom.toFixed(0)}`);
    }
    for (const a of document.getAnimations()) {
      const t = a.effect?.getTiming?.();
      if (t && (t.iterations === Infinity || t.iterations > 3)) out.anim.push(String(a.animationName ?? a.id ?? 'animation'));
    }
    return out;
  }, { presenter, w, h });
  check(`${label}: no scrollbars / overflow`, !r.scroll.length, r.scroll.length ? { at: r.scroll.slice(0, 5) } : {});
  check(`${label}: essentials inside the 4 % safe area`, !r.unsafe.length, r.unsafe.length ? { at: r.unsafe.slice(0, 5) } : {});
  check(`${label}: nothing flashes (no repeating animation)`, !r.anim.length, r.anim.length ? { at: r.anim } : {});
  if (presenter) {
    check(`${label}: presenter text ≥ 20 px @1080p`, !r.small.length, r.small.length ? { at: r.small.slice(0, 6), n: r.small.length } : {});
    check(`${label}: presenter key figures ≥ 48 px @1080p`, !r.keySmall.length, r.keySmall.length ? { at: r.keySmall.slice(0, 4) } : {});
  }
  const axe = await new AxeBuilder({ page }).withRules(['color-contrast']).analyze();
  const bad = axe.violations.flatMap((v) => v.nodes.map((n) => `${n.target.join(' ')} ${n.any[0]?.data?.contrastRatio ?? ''}`));
  check(`${label}: axe contrast (WCAG AA)`, !bad.length, bad.length ? { at: bad.slice(0, 5), n: bad.length } : {});
}

// ---- 1. views × sizes × themes × modes ----
const VIEWS = [['map', []], ['3d', ['m']], ['mission', ['n']], ['scenario', ['s']], ['checklist', ['c']], ['debrief', ['d']], ['help', ['Shift+Slash']]];
const SIZES = QUICK ? [[1920, 1080]] : [[1920, 1080], [1280, 720]];
const THEMES = QUICK ? ['dark'] : ['dark', 'light'];
for (const [w, h] of SIZES) for (const theme of THEMES) for (const mode of ['normal', 'presenter']) {
  const { page, ctx, errors } = await open({ w, h, theme });
  const primed = await prime(page, 330);       // mid-mission: drones flying, failures shown
  check(`${w}x${h} ${theme} ${mode}: replay data on screen before the layout checks`, primed);
  await page.waitForTimeout(2500);
  if (mode === 'presenter') { await page.keyboard.press('p'); await page.waitForTimeout(800); }
  for (const [view, keys] of VIEWS) {
    for (const k of keys) await page.keyboard.press(k);
    await page.waitForTimeout(view === 'checklist' ? 4500 : view === '3d' ? 2500 : 1000);
    const label = `${view} ${w}x${h} ${theme} ${mode}`;
    if (view === 'map') {
      await waitFor(page, () => window.__dashMap?.markers >= 6, 30);
      await page.screenshot({ path: `${OUT}/dashboard_${w}x${h}_${theme}_${mode}.png` });
    }
    await page.screenshot({ path: `${OUT}/views/${view}_${w}x${h}_${theme}_${mode}.jpg`, type: 'jpeg', quality: 80 });
    await layoutChecks(page, label, { presenter: mode === 'presenter', w, h });
    await page.keyboard.press('Escape');
    if (view === '3d') await page.keyboard.press('m');
    await page.waitForTimeout(300);
  }
  check(`${w}x${h} ${theme} ${mode}: no page errors`, !errors.length, errors.length ? { e: errors.slice(0, 2) } : {});
  await ctx.close();
}

// ---- 2. features (1920x1080 dark) ----
{
  const { page, ctx, errors } = await open();
  await prime(page, 300);
  await ensurePlay(page);                       // play: trails, interpolation
  await page.waitForTimeout(6000);
  const m = await page.evaluate(() => window.__dashMap);
  check('map: 6 fixed-size numbered markers, trails, planned paths', m.markers === 6 && m.trails >= 3 && m.paths >= 1, m);
  check('map: survey partitions outlined per drone', m.partitions >= 3, { partitions: m.partitions });
  check('map: photo footprints + growing map cells', m.footprints > 10 && m.cells > 100, { footprints: m.footprints, cells: m.cells });
  check('map: wind indicator', /Wind/.test(await page.locator('.map-wind').textContent()), { text: await page.locator('.map-wind').textContent() });
  check('map: fallback basemap labelled as such', /Fallback map/.test(await page.locator('.map-tl').textContent()));
  // interpolation: marker moves every frame, not only on the 4 Hz telemetry updates
  // per drawn frame: did any marker move while the telemetry time stayed the same?
  const interp = await page.evaluate(() => new Promise((res) => {
    let prev = null, moved = 0, frames = 0;
    const t0 = performance.now();
    const step = () => {
      const cur = { xy: JSON.stringify(window.__dashMap.xy), t: window.__dashSimT };
      if (prev) { frames++; if (cur.t === prev.t && cur.xy !== prev.xy) moved++; }
      prev = cur;
      if (performance.now() - t0 < 3000) requestAnimationFrame(step); else res({ frames, moved_between_updates: moved });
    };
    requestAnimationFrame(step);
  }));
  check('map: positions interpolated between telemetry updates', interp.moved_between_updates >= 2, interp);
  // re-allocation redraw: seek after drone 3 lost its lanes, partitions differ
  // cards
  const cards = await page.locator('.card').evaluateAll((cs) => cs.map((c) => c.textContent));
  check('cards: battery, alt, speed, GPS, mode, attitude, health', cards.length === 6 && cards.every((t) => ['Altitude', 'Speed', 'Battery', 'Mode', 'GPS', 'Attitude', 'Health'].every((k) => t.includes(k))));
  check('cards: active failures shown (drone 3 motor)', /motor/.test(cards[2] ?? ''), { card3: (cards[2] ?? '').slice(0, 200) });
  // camera
  const cam = await page.locator('.camera img').evaluate((im) => {
    const b = im.getBoundingClientRect(); const fit = getComputedStyle(im).objectFit;
    const s = fit === 'contain' ? Math.min(b.width / im.naturalWidth, b.height / im.naturalHeight) : b.width / im.naturalWidth;
    return { nw: im.naturalWidth, nh: im.naturalHeight, box: [Math.round(b.width), Math.round(b.height)], fit, scale: +s.toFixed(3),
      aspect_ok: fit === 'contain' || Math.abs(b.width / b.height - im.naturalWidth / im.naturalHeight) < 0.02 };
  });
  check('camera: JPEG frame, aspect kept (object-fit contain), ≤ 2x upscale', cam.nw > 0 && cam.aspect_ok && cam.scale <= 2.001, cam);
  check('camera: drone number + sim time overlay', /t = \d/.test(await page.locator('.camera').textContent()));
  // 1-9 selects the camera drone
  await page.keyboard.press('4');
  await page.waitForTimeout(1500);
  check('key 4: selects drone 4 (camera + card ring)', /drone 4/i.test(await page.locator('.camera').getAttribute('aria-label')) && (await page.locator('.card.selected').textContent()).includes('Drone 4'));
  // F follow
  await page.keyboard.press('f');
  await page.waitForTimeout(500);
  check('key F: follow camera on', /following drone 4/.test(await page.locator('.view-tag').textContent()));
  await page.keyboard.press('f');
  // T theme
  const th0 = await page.evaluate(() => document.documentElement.dataset.theme);
  await page.keyboard.press('t');
  const th1 = await page.evaluate(() => document.documentElement.dataset.theme);
  check('key T: theme toggles', th0 !== th1, { th0, th1 });
  await page.keyboard.press('t');
  // + / - scale (3D point size follows)
  await page.keyboard.press('m');
  await page.waitForTimeout(2500);
  const s0 = await page.evaluate(() => window.__dash3dSize);
  await page.keyboard.press('Equal');
  await page.waitForTimeout(600);
  const s1 = await page.evaluate(() => window.__dash3dSize);
  await page.keyboard.press('Minus');
  const d3 = await page.evaluate(() => {
    const c = document.querySelector('.scene3d canvas'); const gl = c?.getContext('webgl2') ?? c?.getContext('webgl');
    return { ...window.__dash3d, drones: window.__dash3dDrones, aa: gl?.getContextAttributes()?.antialias };
  });
  check('3D: swarm + growing map, antialias on', d3.points > 100 && d3.drones === 6 && d3.aa === true, d3);
  check('key +: 3D point size follows the scale', s1 > s0, { s0, s1 });
  await page.keyboard.press('m');
  // events + timeline
  const evN = await page.locator('.eventlog li').count();
  check('event log: entries with severity', evN > 3 && (await page.locator('.eventlog .ev-sev').first().textContent()).length > 2, { entries: evN });
  const marks = await page.locator('.tl-mark').count();
  check('timeline: warning/critical markers', marks >= 2, { marks });
  const pos0 = await page.evaluate(() => window.__dashReplay?.pos);
  await seek(page, 120);
  const moved = await waitFor(page, () => Math.abs((window.__dashReplay?.pos ?? 0) - 120) < 5, 10);
  check('timeline: scrubbing seeks the replay', !!moved, { from: pos0, to: await page.evaluate(() => window.__dashReplay?.pos) });
  // Space: toggles replay, no scroll, focused button not pressed
  await page.locator('.tl-play').focus();
  const p0 = await page.evaluate(() => window.__dashReplay?.playing);
  await page.keyboard.press('Space');
  await page.waitForTimeout(1200);
  const p1 = await page.evaluate(() => window.__dashReplay?.playing);
  check('Space: pauses once even with a button focused, page does not scroll', p0 !== p1 && (await page.evaluate(() => window.scrollY)) === 0, { p0, p1 });
  await page.keyboard.press('Space');
  // typing: shortcuts ignored in a field
  await page.keyboard.press('n');
  await page.locator('.mission input').first().focus();
  await page.keyboard.type('mp3t');
  await page.waitForTimeout(400);
  const typed = await page.evaluate(() => ({ view: document.querySelector('.view-tag')?.textContent, presenter: document.documentElement.dataset.presenter ?? null, sel: document.querySelector('.card.selected .card-title')?.textContent }));
  check('typing in a field: shortcuts ignored', /2D/.test(typed.view) && !typed.presenter && /4/.test(typed.sel), typed);
  check('mission panel: start disabled with reason in replay', await page.locator('.mission button', { hasText: 'Assign and start' }).isDisabled() && (await page.locator('.mission .scenario-result').textContent()).length > 10);
  await page.keyboard.press('Escape');
  await page.locator('body').click({ position: { x: 5, y: 5 } });
  await page.keyboard.press('s');
  check('scenario panel: opens, says why injection is off in replay', (await page.locator('.scenario').textContent()).length > 20);
  await page.keyboard.press('Escape');
  // checklist: lines not animated before they ran
  await page.keyboard.press('c');
  await page.waitForTimeout(100);
  const early = await page.locator('.checklist li').evaluateAll((ls) => ls.map((l) => l.textContent));
  await page.waitForTimeout(4500);
  const late = await page.locator('.checklist li').evaluateAll((ls) => ls.map((l) => l.textContent));
  check('checklist: later lines read "Not checked yet" before they run', early.slice(-3).every((t) => /Not checked yet/.test(t)), { last: early.at(-1) });
  check('checklist: every line has a result after it ran', late.length >= 10 && late.every((t) => !/Not checked yet|Checking/.test(t)), { n: late.length });
  await page.keyboard.press('Escape');
  await page.keyboard.press('d');
  check('debrief: ≤ 6 headline figures', (await page.locator('.debrief .debrief-fig').count()) <= 6 && (await page.locator('.debrief .debrief-fig').count()) >= 4);
  await page.keyboard.press('Escape');
  await page.keyboard.press('Shift+Slash');
  check('? opens the keyboard help', (await page.locator('.help kbd').count()) >= 10);
  await page.keyboard.press('Escape');
  check('replay mode labelled in the same UI', /Replay/.test(await page.locator('.topbar').textContent()));
  check('features: no page errors', !errors.length, errors.length ? { e: errors.slice(0, 2) } : {});
  await ctx.close();
}

// ---- 3. presenter: cursor, banner, same-moment card + timeline ----
{
  const { page, ctx } = await open();
  await waitFor(page, () => document.querySelector('.tl-scrub'), 60);
  await page.keyboard.press('p');
  await page.mouse.move(400, 400);
  await page.waitForTimeout(500);
  const c0 = await page.evaluate(() => getComputedStyle(document.body).cursor);
  const c1 = await waitFor(page, () => getComputedStyle(document.body).cursor === 'none' && performance.now(), 6);
  const presenterOn = await page.evaluate(() => document.documentElement.dataset.presenter ?? null);
  check('presenter: cursor hides after 3 s', c0 !== 'none' && !!c1, { c0, hidden: !!c1, presenterOn });
  // first critical in the bag, then play into it watching the DOM
  const crit = await page.evaluate(() => (window.__dashReplay?.marks ?? []).find((m) => m.severity === 'critical'));
  if (!crit) check('presenter: a critical event to test the banner with', false);
  else {
    await page.evaluate(() => {
      window.__seen = {};
      new MutationObserver(() => {
        const t = performance.now();
        if (!window.__seen.banner && document.querySelector('.banner')) window.__seen.banner = t;
        if (!window.__seen.card && document.querySelector('.card[data-status="critical"]')) window.__seen.card = t;
      }).observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true });
    });
    await seek(page, Math.max(0, crit.pos - 6));
    await ensurePlay(page);
    await page.waitForTimeout(1500);
    await page.evaluate(() => { window.__seen = {}; });
    const seen = await waitFor(page, () => window.__seen.banner && window.__seen, 30);
    check('presenter: critical banner appears', !!seen, { event: crit.text });
    if (seen) {
      const b = await page.locator('.banner').boundingBox();
      check('presenter: banner full width', b.width >= 1920 * 0.9, { width: b.width });
      await page.waitForTimeout(8200);
      check('presenter: banner stays ≥ 8 s', (await page.locator('.banner').count()) === 1);
      await page.keyboard.press('Enter');
      await page.waitForTimeout(300);
      check('presenter: Enter acknowledges the banner', (await page.locator('.banner').count()) === 0);
      const s = await page.evaluate(() => window.__seen);
      check('presenter: card + banner change at the same moment', s.card != null && Math.abs(s.card - s.banner) < 60, s);
    }
  }
  await ctx.close();
}

// ---- 4. camera states via the WebSocket (drop drone 2's channel; stall drone 1's frames) ----
{
  let stall = false;
  const chans = new Map(), subs = new Map();
  const { page, ctx } = await open({ ws: (ws) => {
    const server = ws.connectToServer();
    server.onMessage((msg) => {
      if (typeof msg === 'string') {
        const o = JSON.parse(msg);
        if (o.op === 'advertise') {
          o.channels = o.channels.filter((c) => { chans.set(c.id, c.topic); return c.topic !== '/dash/drone_2/image'; });
          return ws.send(JSON.stringify(o));
        }
        return ws.send(msg);
      }
      const buf = Buffer.from(msg);
      if (stall && buf[0] === 1 && chans.get(subs.get(buf.readUInt32LE(1))) === '/dash/drone_1/image') return;
      ws.send(msg);
    });
    ws.onMessage((msg) => {
      if (typeof msg === 'string') { const o = JSON.parse(msg); if (o.op === 'subscribe') for (const s of o.subscriptions) subs.set(s.id, s.channelId); }
      server.send(msg);
    });
  } });
  await prime(page, 300);
  await ensurePlay(page);
  await waitFor(page, () => document.querySelector('.camera img'), 60);
  await page.keyboard.press('2');
  await page.waitForTimeout(800);
  check('camera: "no signal" when a drone has no camera topic', (await page.locator('.camera').getAttribute('data-state')) === 'nosignal', { text: await page.locator('.camera-state').textContent().catch(() => '') });
  await page.keyboard.press('1');
  stall = true;
  const st = await waitFor(page, () => document.querySelector('.camera')?.dataset.state === 'caution', 15);
  check('camera: "stalled" (distinct) when frames stop while the sim runs', !!st, { text: await page.locator('.camera-state').textContent().catch(() => '') });
  await page.screenshot({ path: `${OUT}/views/camera_states_stalled.jpg`, type: 'jpeg', quality: 80 });
  stall = false;
  await page.keyboard.press('Space');
  const ps = await waitFor(page, () => /Paused/.test(document.querySelector('.camera-state')?.textContent ?? ''), 10);
  check('camera: "paused" while the replay is paused', !!ps);
  await page.keyboard.press('Space');
  await ctx.close();
}

// ---- 5. offline + stale states on every panel ----
{
  const { page, ctx } = await open({ ws: (ws) => ws.close() });
  await page.waitForTimeout(4000);
  const panels = await page.evaluate(() => [...document.querySelectorAll('[data-essential]')].map((e) => [e.className, e.textContent.trim().slice(0, 60)]));
  check('offline: every panel shows a state', panels.length >= 4 && panels.every(([, t]) => t.length > 3), { panels });
  check('offline: link shown as offline', /Offline|No connection|Connecting/i.test(await page.locator('.topbar').textContent()));
  await page.screenshot({ path: `${OUT}/views/state_offline.jpg`, type: 'jpeg', quality: 80 });
  await ctx.close();
}
{
  let drop = false;
  const { page, ctx } = await open({ ws: (ws) => {
    const server = ws.connectToServer();
    server.onMessage((m) => { if (!(drop && typeof m !== 'string')) ws.send(m); });
    ws.onMessage((m) => server.send(m));
  } });
  await prime(page, 300);
  await ensurePlay(page);
  await page.waitForTimeout(2000);
  drop = true;
  const stale = await waitFor(page, () => [...document.querySelectorAll('.card')].every((c) => /stale|no data/i.test(c.dataset.status ?? '') || /Stale|No data/.test(c.textContent)), 20);
  check('stale: cards marked stale when telemetry stops', !!stale, { status: await page.locator('.card').first().getAttribute('data-status') });
  await page.screenshot({ path: `${OUT}/views/state_stale.jpg`, type: 'jpeg', quality: 80 });
  await ctx.close();
}

// ---- 6. /calibrate ----
for (const [w, h] of SIZES) {
  const { page, ctx } = await open({ w, h });
  await page.goto(URL + '/calibrate');
  await page.waitForTimeout(1000);
  await page.screenshot({ path: `${OUT}/calibrate_${w}x${h}.png` });
  const r = await page.evaluate(() => ({ safe: !!document.querySelector('.cal-safe'), t20: parseFloat(getComputedStyle(document.querySelector('.cal-t20')).fontSize), sc: document.documentElement.scrollHeight <= innerHeight + 1 }));
  check(`/calibrate ${w}x${h}: safe frame, 20 px sample, no scroll`, r.safe && Math.abs(r.t20 - (20 * h) / 1080) < 0.6 && r.sc, r);
  await layoutChecks(page, `/calibrate ${w}x${h}`, { presenter: false, w, h });
  await ctx.close();
}

await browser.close();
const failed = results.filter((r) => !r.ok);
writeFileSync(`${OUT}/verify.json`, JSON.stringify({ when: new Date().toISOString(), passed: results.length - failed.length, failed: failed.length, results }, null, 1));
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
