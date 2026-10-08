// Screenshots of key app states for design reviews and slides (docs/design/brief.md).
//   node scripts/shots.mjs [outDir] [baseUrl]
import { chromium } from '@playwright/test';
import { mkdir } from 'node:fs/promises';

const out = process.argv[2] ?? 'shots';
const base = process.argv[3] ?? 'http://127.0.0.1:8765';
const states = [
  { name: 'explore-empty', path: '/' },
  { name: 'explore-planted', path: '/?example=office-notice-planted&op=balanced' },
  { name: 'explore-system', path: '/?example=travel-policy-planted&op=balanced' },
  { name: 'explore-clean', path: '/?example=printer-howto&op=balanced' },
  { name: 'compare', path: '/compare' },
];
const widths = [
  { tag: 'desktop', width: 1440, height: 1000 },
  { tag: 'phone', width: 390, height: 844 },
];

await mkdir(out, { recursive: true });
const browser = await chromium.launch();
for (const w of widths) {
  const page = await browser.newPage({ viewport: { width: w.width, height: w.height } });
  for (const s of states) {
    await page.goto(base + s.path, { waitUntil: 'networkidle' });
    await page.waitForTimeout(600); // the held-lane motion
    await page.screenshot({ path: `${out}/${s.name}-${w.tag}.png`, fullPage: true });
  }
  await page.close();
}
await browser.close();
console.log(`screenshots in ${out}`);
