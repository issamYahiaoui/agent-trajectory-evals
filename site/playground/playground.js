// The Trail playground. presets.json (written by scripts/build_site.py) holds the examples, the
// result the package gave for each at build time, and the wheel of this exact version. The page
// shows that recorded result at once, labelled as recorded, then loads the wheel into Pyodide and
// from then on every verdict is computed live in the browser. Nothing is sent anywhere.

const $ = (id) => document.getElementById(id);
const els = {
  presets: $('presets'), trajectory: $('trajectory'), assertions: $('assertions'), run: $('run'),
  status: $('status'), error: $('error'), summary: $('summary'), checks: $('checks'),
  steps: $('steps'), stepsBlock: $('steps-block'), meta: $('run-meta'),
};
const MAX_CHARS = 1_000_000;
let config = null;
let engine = null;
let pending = null;
// A state is a shape and a word (ink.css .state): filled when live, half when recorded, a
// diamond when something failed.
const STATE_SHAPE = { live: 'ok', recorded: 'warn', loading: 'warn', error: 'fail' };

function setStatus(state, text) {
  els.status.dataset.state = state;
  els.status.className = `status state ${STATE_SHAPE[state]}`;
  els.status.textContent = text;
}

function el(tag, props = {}, text) {
  const node = Object.assign(document.createElement(tag), props);
  if (text !== undefined) node.textContent = text;
  return node;
}

function describeStep(step) {
  if (step.type === 'llm_call') return `model ${step.name}`;
  const args = Object.entries(step.arguments).map(([k, v]) => `${k}=${JSON.stringify(v)}`);
  return `${step.name}(${args.join(', ')})`;
}

// A check is a shared block: its verdict, assertion and line in the caption, then the
// explanation (as text ink.js can copy) when it failed, or the one-line message when it passed.
function checkBlock(check) {
  const block = el('figure', { className: 'block check' });
  block.dataset.passed = String(check.passed);
  const head = el('span');
  head.append(el('span', { className: `state ${check.passed ? 'ok' : 'fail'}` }, check.passed ? 'pass' : 'fail'));
  head.append(el('code', {}, check.name));
  head.append(el('span', { className: 'meta' }, `line ${check.line}`));
  const caption = el('figcaption');
  caption.append(head);
  block.append(caption);
  if (check.passed) {
    block.append(el('p', {}, check.message));
  } else {
    const code = el('code', {}, check.explanation);
    code.dataset.lang = 'text';
    const pre = el('pre');
    pre.append(code);
    block.append(pre);
    window.ink?.code(code);
  }
  return block;
}

function stepRow(step, offending) {
  const row = el('tr');
  row.append(el('td', { className: 'num' }, String(step.index)));
  row.append(el('td', {}, step.type));
  const call = el('td');
  call.append(el('code', {}, describeStep(step)));
  row.append(call);
  const note = el('td', {}, step.error ? `error: ${step.error}` : '');
  if (offending) {
    row.className = 'offending';
    note.append(el('span', { className: 'tag' }, 'offending step'));
  }
  row.append(note);
  return row;
}

function render(result) {
  els.error.hidden = !result.error;
  els.error.textContent = result.error ?? '';
  const checks = result.checks ?? [];
  const failed = checks.filter((c) => !c.passed);
  els.summary.textContent = result.error ? '' :
    `${checks.length - failed.length} passed, ${failed.length} failed`;
  els.checks.replaceChildren(...checks.map(checkBlock));
  els.stepsBlock.hidden = !result.run;
  const body = els.steps.tBodies[0];
  body.replaceChildren();
  // A new run is shown in step order; a header sort applies until the next result.
  for (const head of els.steps.tHead.rows[0].cells) head.removeAttribute('aria-sort');
  if (!result.run) return;
  const run = result.run;
  els.meta.textContent = `Steps · ${run.format} · run ${run.run_id} · ` +
    `stopped: ${run.stop_reason} · cost $${run.cost_usd}`;
  const offending = new Set(failed.map((c) => c.offending_step).filter((i) => i !== null));
  body.append(...run.steps.map((step) => stepRow(step, offending.has(step.index))));
}

function evaluate() {
  const trajectory = els.trajectory.value;
  if (trajectory.length > MAX_CHARS) {
    render({ error: `Run: longer than ${MAX_CHARS.toLocaleString()} characters`, checks: [] });
    return;
  }
  try {
    render(JSON.parse(engine(trajectory, els.assertions.value)));
  } catch (error) {
    render({ error: `The engine failed: ${error.message ?? error}`, checks: [] });
  }
}

function schedule() {
  if (!engine) {
    setStatus('loading', 'Edited. The Python engine is still loading; the result updates when it is ready.');
    return;
  }
  clearTimeout(pending);
  pending = setTimeout(evaluate, 250);
}

function choose(preset, button) {
  for (const other of els.presets.querySelectorAll('button')) {
    other.setAttribute('aria-pressed', String(other === button));
  }
  els.trajectory.value = preset.trajectory;
  els.assertions.value = preset.assertions;
  if (engine) {
    evaluate();
  } else {
    render(preset.recorded);
  }
}

async function loadEngine() {
  const { loadPyodide } = await import(config.pyodide + 'pyodide.mjs');
  const pyodide = await loadPyodide({ indexURL: config.pyodide });
  await pyodide.loadPackage(['pydantic', 'micropip']);
  pyodide.globals.set('wheel_url', new URL(config.wheel, location.href).href);
  // No dependency resolution: pydantic comes from Pyodide, and pytest is not needed here.
  await pyodide.runPythonAsync('import micropip\nawait micropip.install(wheel_url, deps=False)');
  return pyodide.pyimport('trajassert.playground').run_json;
}

async function main() {
  config = await (await fetch('presets.json')).json();
  config.presets.forEach((preset, i) => {
    const button = el('button', { type: 'button', className: 'chip' }, preset.title);
    button.addEventListener('click', () => choose(preset, button));
    els.presets.append(button);
    if (i === 0) choose(preset, button);
  });
  setStatus('recorded', `Recorded result from trajassert ${config.version}, computed when this ` +
    'site was built. Loading the live engine (Pyodide)…');
  els.trajectory.addEventListener('input', schedule);
  els.assertions.addEventListener('input', schedule);
  els.run.addEventListener('click', () => (engine ? evaluate() : schedule()));
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      els.run.click();
    }
  });
  try {
    engine = await loadEngine();
  } catch (error) {
    setStatus('error', `Could not load the Python engine (${error.message ?? error}). ` +
      'The result shown is the recorded one.');
    return;
  }
  setStatus('live', `Live: trajassert ${config.version} running in your browser with Pyodide.`);
  evaluate();
}

main().catch((error) => setStatus('error', `The playground failed to start: ${error.message ?? error}`));
