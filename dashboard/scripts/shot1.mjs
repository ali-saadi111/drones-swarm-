// One 1920x1080 screenshot of the running dashboard: node scripts/shot1.mjs OUT.jpg [URL]
import { chromium } from 'playwright';
const [out, url = 'http://localhost:3000/'] = process.argv.slice(2);
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
await page.goto(url, { waitUntil: 'networkidle' });
await page.waitForTimeout(8000);
await page.screenshot({ path: out, type: 'jpeg', quality: 85 });
await browser.close();
console.log('SHOT ' + out);
