// Screenshots at 1920x1080 and 1280x720 + projector-rule checks:
// axe-core contrast (AA 4.5:1 and enhanced 7:1), no scroll, no font weight below 400,
// 4 % safe area. Needs the dashboard (next start) and live telemetry.
//   node scripts/shots.mjs [outDir] [url]
import { mkdirSync, writeFileSync } from 'node:fs';
import { chromium } from 'playwright';
import AxeBuilder from '@axe-core/playwright';

const out = process.argv[2] ?? '../docs/screenshots/phase2';
const url = process.argv[3] ?? 'http://localhost:3000/';
mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
const report = [];
for (const [w, h] of [[1920, 1080], [1280, 720]]) {
  {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    await ctx.addInitScript(() => localStorage.setItem('dash.scale', '1'));
    const page = await ctx.newPage();
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.waitForSelector('.dcard', { timeout: 30000 });
    await page.waitForTimeout(3000);
    const file = `${out}/dashboard_${w}x${h}.png`;
    await page.screenshot({ path: file });
    const layout = await page.evaluate(() => {
      const d = document.documentElement;
      const weights = new Set();
      let minWeight = 1000;
      for (const el of document.querySelectorAll('body *')) {
        if (!el.childNodes.length || ![...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
        const fw = parseInt(getComputedStyle(el).fontWeight, 10);
        weights.add(fw); minWeight = Math.min(minWeight, fw);
      }
      const screen = document.querySelector('.screen').getBoundingClientRect();
      const inner = document.querySelector('.topbar').getBoundingClientRect();
      const content = document.querySelector('.content').getBoundingClientRect();
      const overflowing = [...document.querySelectorAll('.dcard, .spot dd')].filter((e) => e.scrollHeight > e.clientHeight + 1).length;
      return {
        scrolls: d.scrollHeight > innerHeight || d.scrollWidth > innerWidth,
        min_font_weight: minWeight, weights: [...weights].sort(),
        safe_area_pct: { left: +(100 * inner.left / innerWidth).toFixed(2), top: +(100 * inner.top / innerHeight).toFixed(2),
          right: +(100 * (innerWidth - content.right) / innerWidth).toFixed(2), bottom: +(100 * (innerHeight - content.bottom) / innerHeight).toFixed(2) },
        clipped_elements: overflowing, cards: document.querySelectorAll('.dcard').length,
        root_font_px: parseFloat(getComputedStyle(d).fontSize),
      };
    });
    const aa = await new AxeBuilder({ page }).withRules(['color-contrast']).analyze();
    const aaa = await new AxeBuilder({ page }).withRules(['color-contrast-enhanced']).analyze();
    const summarise = (r) => ({ violations: r.violations.reduce((n, v) => n + v.nodes.length, 0), passes: r.passes.reduce((n, v) => n + v.nodes.length, 0),
      failing: r.violations.flatMap((v) => v.nodes.map((n) => ({ target: n.target.join(' '), text: n.any?.[0]?.message?.slice(0, 120) }))).slice(0, 12) });
    report.push({ viewport: `${w}x${h}`, file, layout, axe_aa_4_5: summarise(aa), axe_aaa_7: summarise(aaa) });
    console.log(`${w}x${h}: AA violations ${summarise(aa).violations}, 7:1 violations ${summarise(aaa).violations}, scroll ${layout.scrolls}, min weight ${layout.min_font_weight}`);
    await ctx.close();
  }
}
await browser.close();
writeFileSync(`${out}/checks.json`, JSON.stringify(report, null, 1));
console.log('SHOTS ' + JSON.stringify(report.map((r) => ({ v: r.viewport, aa: r.axe_aa_4_5.violations, aaa: r.axe_aaa_7.violations, scroll: r.layout.scrolls, clip: r.layout.clipped_elements, w: r.layout.min_font_weight, safe: r.layout.safe_area_pct }))));
