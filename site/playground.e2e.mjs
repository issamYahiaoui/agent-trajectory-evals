// End-to-end test of the playground in Chromium, against a local build or the live site:
//   node site/playground.e2e.mjs http://localhost:8000
// It checks the default example's result, the live engine, an edited assertion that fails with
// the offending step marked, a second preset, a readable input error, the keyboard shortcut and
// the phone layout, then the black and white theme on every page: dark by default whatever the
// system preference, an icon switch to light that is remembered, and the shared header. Last,
// the layout of every page at 375, 768 and 1440px: one left and one right edge, the section
// rhythm (88, 12, 24px) and blocks whose text starts 16px in. Exits non-zero on the first
// failure.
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
  const marked = await page.locator('#steps tr.offending td').allTextContents();
  check(
    marked[0] === '3' && marked[2].startsWith('issue_refund'),
    'the offending step is highlighted in the steps table',
  );

  await page.click('text=Refund before the policy check');
  await waitForSummary(page, '5 passed, 2 failed');
  const failures = await page.locator('.check[data-passed="false"] code').allTextContents();
  check(
    failures.some((name) => name.startsWith('called_in_order')),
    'the regression preset fails called_in_order',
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
    check(await page.evaluate(() => document.documentElement.dataset.theme !== 'light'), `${path} opens dark`);
    check(await background() === 'rgb(10, 10, 10)', `${path} has the dark page colour`);
    const header = await page.locator('header.top a, header.top button').allTextContents();
    check(
      JSON.stringify(header.map((t) => t.trim())) === JSON.stringify(['Trail', 'All projects', 'GitHub', '']),
      `${path} header: name, All projects, GitHub, then the theme icon`,
    );
    const label = await page.getAttribute('header.top button.theme', 'aria-label');
    check(label === 'Light theme', `${path} theme switch is an icon labelled "${label}"`);
  }
  await page.goto(`${base}/playground/`);
  await page.click('header.top button.theme');
  check(await page.evaluate(() => document.documentElement.dataset.theme) === 'light', 'the switch turns light on');
  check(await background() === 'rgb(255, 255, 255)', 'the light theme has a white page');
  await page.goto(`${base}/`);
  check(await page.evaluate(() => document.documentElement.dataset.theme) === 'light', 'the light theme is remembered');
  await page.click('header.top button.theme');
  check(await page.evaluate(() => document.documentElement.dataset.theme !== 'light'), 'the switch goes back to dark');
  await context.close();
}

// Measures every page with getBoundingClientRect. Edges and gaps must match to the pixel.
function measure() {
  const box = (el) => el.getBoundingClientRect();
  const main = document.querySelector('main');
  const style = getComputedStyle(main);
  const left = box(main).left + parseFloat(style.paddingLeft);
  const right = box(main).right - parseFloat(style.paddingRight);
  const icon = box(document.querySelector('header .theme'));
  const misses = [];
  const near = (what, got, want) => {
    if (Math.abs(got - want) > 0.5) misses.push(`${what}: ${got.toFixed(1)} instead of ${want.toFixed(1)}`);
  };
  near('brand left edge', box(document.querySelector('header .brand')).left, left);
  near('h1 left edge', box(main.querySelector('h1')).left, left);
  // The icon (20px, centred in its 44px button), not the button, sits on the right edge.
  near('theme icon right edge', icon.right - 12, right);
  const centres = [...document.querySelectorAll('header .brand, header nav a, header .theme')]
    .map((el) => box(el).top + box(el).height / 2);
  centres.forEach((centre, i) => near(`header item ${i} centre line`, centre, centres[0]));
  for (const section of main.querySelectorAll(':scope > .section')) {
    const id = section.getAttribute('aria-labelledby');
    near(`#${id} starts after the last section`, box(section).top - box(section.previousElementSibling).bottom, 88);
    const shown = [...section.children].filter((el) => getComputedStyle(el).display !== 'none');
    near(`#${id} heading to intro`, box(shown[1]).top - box(shown[0]).bottom, 12);
    for (let i = 2; i < shown.length; i++) {
      near(`#${id} intro to content`, box(shown[i]).top - box(shown[i - 1]).bottom, 24);
    }
  }
  for (const block of main.querySelectorAll('.block')) {
    const outer = box(block);
    if (outer.left < left - 0.5 || outer.right > right + 0.5) misses.push('a block crosses the page edges');
    const caption = block.querySelector('figcaption');
    const range = document.createRange();
    range.selectNodeContents(caption.firstElementChild?.matches('button, input') === false ? caption.firstElementChild : caption);
    const text = range.getClientRects()[0];
    // 16px in from the inner edge of the 1px border.
    if (text) near(`"${caption.textContent.slice(0, 20)}" starts 16px in`, text.left - outer.left - 1, 16);
    const copy = caption.querySelector('.copy');
    if (copy) {
      range.selectNodeContents(copy);
      near('Copy ends 16px in', outer.right - 1 - range.getBoundingClientRect().right, 16);
    }
  }
  const overflow = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  if (overflow > 0) misses.push(`the page scrolls sideways by ${overflow}px`);
  return misses;
}

async function layout(browser) {
  for (const width of [375, 768, 1440]) {
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    const page = await context.newPage();
    for (const theme of ['dark', 'light']) {
      for (const path of ['/', '/playground/', '/report.html', '/404.html']) {
        await page.goto(`${base}${path}`);
        if (theme === 'light') await page.evaluate(() => { document.documentElement.dataset.theme = 'light'; });
        if (path === '/playground/') await waitForSummary(page, '7 passed, 0 failed');
        await page.evaluate(() => document.fonts.ready);
        const misses = await page.evaluate(measure);
        check(misses.length === 0, `${path} at ${width}px, ${theme}: edges, rhythm and insets (${misses.join('; ')})`);
      }
    }
    await context.close();
  }
}

const browser = await chromium.launch();
try {
  await desktop(browser);
  await phone(browser);
  await themes(browser);
  await layout(browser);
} finally {
  await browser.close();
}
