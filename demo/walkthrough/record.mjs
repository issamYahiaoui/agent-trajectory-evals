// Plays the scenes from build.py in Chromium, records them, and encodes with ffmpeg:
//   docs/walkthrough.mp4  the 1-3 minute walkthrough with captions
//   assets/demo.gif       the short README demo (under 30 s, under 5 MB)
//   assets/demo.png       the still fallback for the demo
// Run `uv run python demo/walkthrough/build.py` first (make walkthrough does both).
import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

// Playwright is resolved like require() would (global install or NODE_PATH), not as an ESM dep.
const { chromium } = createRequire(import.meta.url)('playwright');
const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..', '..');
const out = join(here, 'out');
const scenes = JSON.parse(readFileSync(join(out, 'scenes.json'), 'utf8'));
const size = { width: 1280, height: 720 };

// The short demo: the passing run, the failure, the score drop, the PR comment.
const SHORT = { 2: 4, 4: 9, 5: 5, 9: 6 };

async function record(plan, still) {
  const dir = mkdtempSync(join(tmpdir(), 'trail-video-'));
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: size, recordVideo: { dir, size } });
  const page = await context.newPage();
  for (const { file, seconds } of plan) {
    await page.goto('file://' + join(out, file));
    await page.waitForLoadState('load');
    if (still && file === still.file) await page.screenshot({ path: still.path });
    await page.waitForTimeout(seconds * 1000);
  }
  await context.close();
  await browser.close();
  const webm = readdirSync(dir).find((name) => name.endsWith('.webm'));
  return join(dir, webm);
}

function ffmpeg(...args) {
  execFileSync('ffmpeg', ['-loglevel', 'error', '-y', ...args], { stdio: 'inherit' });
}

const full = await record(scenes);
// The recording starts on about:blank; trim the first half second.
ffmpeg('-ss', '0.5', '-i', full, '-c:v', 'libx264', '-preset', 'slow', '-crf', '30',
  '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-an', join(root, 'docs', 'walkthrough.mp4'));

const shortPlan = Object.entries(SHORT).map(([index, seconds]) => ({ file: scenes[index].file, seconds }));
const short = await record(shortPlan, { file: scenes[4].file, path: join(root, 'assets', 'demo.png') });
const palette = join(tmpdir(), 'trail-palette.png');
const filters = 'fps=8,scale=960:-1:flags=lanczos';
ffmpeg('-ss', '0.5', '-i', short, '-vf', `${filters},palettegen=max_colors=96`, palette);
ffmpeg('-ss', '0.5', '-i', short, '-i', palette, '-lavfi', `${filters}[x];[x][1:v]paletteuse=dither=none`,
  join(root, 'assets', 'demo.gif'));

for (const file of ['docs/walkthrough.mp4', 'assets/demo.gif', 'assets/demo.png']) {
  console.log(file, (statSync(join(root, file)).size / 1e6).toFixed(2), 'MB');
}
