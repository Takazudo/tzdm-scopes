// Opens the demo in Chromium: node web/test.mjs [demo.html] [screenshot.png]
import { createRequire } from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT ?? 'playwright'); // CI: playwright-core with the installed Chrome
const file = path.resolve(process.argv[2] ?? new URL('dist/index.html', import.meta.url).pathname);
const browser = await chromium.launch(process.env.BROWSER_CHANNEL ? { channel: process.env.BROWSER_CHANNEL } : {});
const failed = [];
const expect = (ok, text) => { if (!ok) failed.push(text); };
try {
  for (const width of [1160, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 1300 }, deviceScaleFactor: 2 });
    page.on('pageerror', (e) => failed.push(`${width}: ${e.message}`));
    page.on('console', (m) => { if (m.type() === 'error') failed.push(`${width}: ${m.text()}`); });
    page.on('request', (r) => { if (!/^(file|data|blob):/.test(r.url())) failed.push(`loads ${r.url()}`); });
    await page.goto(pathToFileURL(file).href);
    // number of dots in the colour of the trace, and a sum that changes with the picture
    const read = () => page.evaluate(() => [...document.querySelectorAll('canvas')].map((c) => {
      const d = c.getContext('2d').getImageData(0, 0, 320, 172).data;
      let lit = 0, sum = 0;
      for (let i = 0; i < d.length; i += 4) { if (d[i] + d[i + 1] + d[i + 2] > 420) lit++; sum = (sum * 31 + d[i] * 7 + d[i + 1]) % 1e9; }
      return { lit, sum };
    }));
    // the slow screens need some time to fill
    let first = await read();
    for (let i = 0; i < 100 && !(first.length === 4 && first.every((s) => s.lit > 700)); i++) {
      await page.waitForTimeout(100);
      first = await read();
    }
    expect(first.length === 4 && first.every((s) => s.lit > 700), `${width}: a screen is empty`);
    const knob = page.getByRole('slider', { name: 'Scope 2, time' });
    await knob.focus();
    await page.keyboard.press('ArrowUp');
    expect(await knob.getAttribute('aria-valuetext') === '50 ms', `${width}: the knob does not turn`);
    await page.waitForTimeout(400);
    const second = await read();
    expect(second[1].sum !== first[1].sum, `${width}: the screen does not follow its knob`);
    expect(second[3].sum !== first[3].sum, `${width}: the slow screen does not roll`);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${width}: wider than the window`);
    if (width === 1160 && process.argv[3]) await page.screenshot({ path: process.argv[3] });
    await page.close();
  }
} finally {
  await browser.close();
}
if (failed.length) { console.error('FAIL browser demo: ' + failed.join('; ')); process.exit(1); }
console.log('PASS browser demo in Chromium');
