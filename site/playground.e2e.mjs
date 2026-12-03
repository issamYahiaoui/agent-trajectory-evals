// End-to-end test of the playground in Chromium, against a local build or the live site:
//   node site/playground.e2e.mjs http://localhost:8000
// It checks the default example's result, the live engine, an edited assertion that fails with
// the offending step marked, a second preset, a readable input error, the keyboard shortcut and
// the phone layout, then the black and white theme on every page: dark by default whatever the
// system preference, a switch to light that is remembered, and the shared header. Exits
// non-zero on the first failure.
import { createRequire } from 'node:module';

// Playwright is resolved like require() would (global install or NODE_PATH), not as an ESM dep.
const { chromium, devices } = createRequire(import.meta.url)('playwright');
const base = (process.argv[2] ?? 'http://localhost:8000').replace(/\/$/, '');
const LIVE_TIMEOUT = 90_000;

function check(condition, message) {
  if (!condition) throw new Error(message);
  console.log(`ok - ${message}`);
}

async function waitForSummary(page, text) {
  await page.waitForFunction(
    (expected) => document.getElementById('summary').textContent.startsWith(expected),
    text,
    { timeout: 15_000 },
  );
}

async function desktop(browser) {
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(`${base}/playground/`);

  await waitForSummary(page, '7 passed, 0 failed');
  check(true, 'the default example shows a result before the engine has loaded');

  await page.waitForSelector('#status[data-state="live"]', { timeout: LIVE_TIMEOUT });
  check(true, 'the live engine loaded in the browser');
  await waitForSummary(page, '7 passed, 0 failed');
  check(true, 'the live engine agrees with the recorded result for the default example');

  await page.fill('#assertions', 'called("lookup_order")\nnever_called("issue_refund")');
  await waitForSummary(page, '1 passed, 1 failed');
  const explanation = await page.textContent('.check[data-passed="false"] pre');
  check(explanation.includes('called at step 3'), 'an edited assertion fails and names step 3');
  const marked = await page.textContent('#steps li.offending');
  check(marked.includes('[3] issue_refund'), 'the offending step is highlighted in the steps');

  await page.click('text=Refund before the policy check');
  await waitForSummary(page, '5 passed, 2 failed');
  const failures = await page.locator('.check[data-passed="false"] code').allTextContents();
  check(
    failures.some((name) => name.startsWith('called_before')),
    'the regression preset fails called_before',
  );

  await page.fill('#assertions', 'calld("lookup_order")');
  await page.waitForSelector('#error:not([hidden])');
  const error = await page.textContent('#error');
  check(error.includes("unknown assertion 'calld'"), 'a typo gives a readable error');

  await page.fill('#trajectory', '{"not": "a run"');
  await page.fill('#assertions', 'called("lookup_order")');
  await page.focus('#assertions');
  await page.keyboard.press('Control+Enter');
  await page.waitForFunction(() => document.getElementById('error').textContent.startsWith('Run:'));
  check(true, 'broken JSON gives a readable error, and Ctrl+Enter runs');

  check(errors.length === 0, `no page errors (${errors.join('; ')})`);
  await page.close();
}

async function phone(browser) {
  const context = await browser.newContext({ ...devices['iPhone 13'] });
  const page = await context.newPage();
  await page.goto(`${base}/playground/`);
  await waitForSummary(page, '7 passed, 0 failed');
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  check(overflow <= 0, 'no horizontal scrolling on a phone');
  await context.close();
}

async function themes(browser) {
  // A visitor whose system prefers light still gets the dark theme first.
  const context = await browser.newContext({ colorScheme: 'light' });
  const page = await context.newPage();
  const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  for (const path of ['/', '/playground/', '/report.html', '/404.html']) {
    await page.goto(`${base}${path}`);
    check(await page.evaluate(() => !document.documentElement.dataset.theme), `${path} opens dark`);
    check(await background() === 'rgb(10, 10, 10)', `${path} has the dark page colour`);
    for (const name of ['GitHub', 'All projects']) {
      check(await page.locator('header.top a', { hasText: name }).count() === 1, `${path} links ${name}`);
    }
  }
  await page.goto(`${base}/playground/`);
  await page.click('[data-theme-toggle]');
  check(await page.evaluate(() => document.documentElement.dataset.theme) === 'light', 'the switch turns light on');
  check(await background() === 'rgb(255, 255, 255)', 'the light theme has a white page');
  await page.goto(`${base}/`);
  check(await page.evaluate(() => document.documentElement.dataset.theme) === 'light', 'the light theme is remembered');
  await page.click('[data-theme-toggle]');
  check(await page.evaluate(() => !document.documentElement.dataset.theme), 'the switch goes back to dark');
  await context.close();
}

const browser = await chromium.launch();
try {
  await desktop(browser);
  await phone(browser);
  await themes(browser);
} finally {
  await browser.close();
}
