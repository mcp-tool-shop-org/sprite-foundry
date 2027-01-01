import assert from 'node:assert/strict';
import { readdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { chromium } from 'playwright-core';

const root = new URL(process.argv[2]);
const axe = createRequire(import.meta.url).resolve('axe-core/axe.min.js');
const browser = await chromium.launch({ channel: 'chrome' });
try {
  const page = await browser.newPage({ colorScheme: 'light' });
  await page.route('**/*', route => {
    if (new URL(route.request().url()).origin === root.origin) return route.continue();
    return route.abort();
  });
  async function visit(url) {
    const response = await page.goto(url.href);
    assert.equal(response?.status(), 200, url.href);
    await page.evaluate(() => document.fonts.ready.then(() => true));
  }
  const pages = readdirSync('dist/handbook', { recursive: true })
    .filter(file => file.endsWith('index.html'));
  assert.ok(pages.length, 'No handbook pages built');
  for (const scheme of ['light', 'dark']) {
    await page.emulateMedia({ colorScheme: scheme });
    for (const file of pages) {
      const url = new URL('handbook/' + file.slice(0, -'index.html'.length), root);
      await visit(url);
      assert.equal(await page.locator('html').getAttribute('data-theme'), scheme, url.href);
      await page.addScriptTag({ path: axe });
      const failures = await page.evaluate(async () => {
        const report = await window.axe.run(document, { runOnly: ['color-contrast'] });
        return report.violations.flatMap(rule => rule.nodes.map(n => [n.target, n.failureSummary]));
      });
      assert.deepEqual(failures, [], url.href + ' ' + JSON.stringify(failures));
    }
    console.log(scheme + ' contrast passed on ' + pages.length + ' handbook pages');
  }
} finally {
  await browser.close();
}
