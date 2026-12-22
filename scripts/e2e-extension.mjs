// End-to-end check of the real unpacked PreAuth Pilot extension in Chromium.
// The /api/check/stream response is fulfilled from a recorded run so this test
// costs no LLM calls; /health and /api/examples still come from the real
// local server (start it first: .venv/bin/python server.py).
//
// Usage: npm run e2e
import { chromium } from 'playwright-core';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const ROOT = resolve(import.meta.dirname, '..');
const EXT = join(ROOT, 'extension');
const SHOTS = join(ROOT, 'docs', 'screenshots');
const record = JSON.parse(readFileSync(join(ROOT, 'logs', 'runs', 'hl7-ready.json'), 'utf8'));

function ndjson(record) {
  const events = [{ type: 'start', run_id: record.run_id, model: record.model, max_iterations: record.max_iterations }];
  for (const note of record.notes || []) events.push({ type: 'note', text: note });
  for (const step of record.steps) events.push({ type: 'step', ...step });
  events.push({
    type: 'final',
    verdict: record.verdict,
    answer: record.answer,
    thought: record.final_thought,
    record,
  });
  return events.map((e) => JSON.stringify(e)).join('\n') + '\n';
}

const server = await fetch('http://127.0.0.1:8000/health').then((r) => r.json()).catch(() => null);
if (!server || !server.ok) {
  console.error('The local server is not running. Start it first: .venv/bin/python server.py');
  process.exit(1);
}

mkdirSync(SHOTS, { recursive: true });
const context = await chromium.launchPersistentContext(mkdtempSync(join(tmpdir(), 'preauth-ext-')), {
  channel: 'chromium',
  headless: true,
  viewport: { width: 460, height: 900 },
  deviceScaleFactor: 2,
  args: [`--disable-extensions-except=${EXT}`, `--load-extension=${EXT}`],
});

let [sw] = context.serviceWorkers();
sw ??= await context.waitForEvent('serviceworker', { timeout: 15000 });
const extensionId = new URL(sw.url()).host;
const panel = await context.newPage();
panel.on('pageerror', (err) => console.error('pageerror:', err.message));
await panel.goto(`chrome-extension://${extensionId}/sidepanel.html`);

await panel.waitForFunction(() => document.querySelector('#connText').textContent.includes('server online'), null, { timeout: 15000 });
await panel.waitForFunction(() => document.querySelector('#message').value.length > 100, null, { timeout: 15000 });
assert.equal(await panel.locator('#formatChip').innerText(), 'HL7 v2');
assert.equal(await panel.locator('#example option').count(), 6);

await panel.screenshot({ path: join(SHOTS, '01-input.png'), fullPage: true });

let streamCalls = 0;
await panel.route('**/api/check/stream', async (route) => {
  streamCalls += 1;
  await route.fulfill({
    status: 200,
    headers: { 'content-type': 'application/x-ndjson', 'access-control-allow-origin': '*' },
    body: ndjson(record),
  });
});

await panel.click('#run');
await panel.waitForFunction(() => document.querySelector('#verdictBadge').textContent === 'READY_TO_SUBMIT', null, { timeout: 15000 });
await panel.waitForFunction(() => document.querySelector('#progress').hidden === true, null, { timeout: 15000 });

const summary = await panel.evaluate(() => ({
  badge: document.querySelector('#verdictBadge').textContent,
  title: document.querySelector('#verdictTitle').textContent,
  answer: document.querySelector('#answer').textContent,
  traceCount: document.querySelector('#traceCount').textContent,
  tools: [...document.querySelectorAll('.step-tool')].map((e) => e.textContent),
  thoughts: [...document.querySelectorAll('.thought')].map((e) => e.textContent),
  details: document.querySelectorAll('#steps details').length,
  bannerVisible: !document.querySelector('#banner').hidden,
  meta: document.querySelector('#verdictMeta').textContent,
}));

assert.equal(streamCalls, 1);
assert.equal(summary.badge, 'READY_TO_SUBMIT');
assert.equal(summary.title, 'Eligible to request prior authorization');
assert.match(summary.answer, /Priya Patel/);
assert.equal(summary.traceCount, '5 tool calls');
assert.deepEqual(summary.tools, record.steps.map((s) => s.tool_name));
assert.equal(summary.thoughts.length, 5);
assert.equal(summary.details, 5);
assert.equal(summary.bannerVisible, false);

await panel.screenshot({ path: join(SHOTS, '02-result.png'), fullPage: true });
await panel.locator('#steps details').first().evaluate((d) => { d.open = true; });
await panel.screenshot({ path: join(SHOTS, '03-step-open.png'), fullPage: true });

const [download] = await Promise.all([
  panel.waitForEvent('download'),
  panel.click('#downloadLog'),
]);
assert.match(download.suggestedFilename(), /^preauth-ready_to_submit-[a-f0-9]+\.json$/);

// Clearing while idle puts the panel back to its empty state.
await panel.click('#clear');
assert.equal(await panel.locator('#message').inputValue(), '');
assert.equal(await panel.evaluate(() => document.querySelector('#result').hidden), true);

await context.close();
console.log(JSON.stringify({ extensionId, streamCalls, ...summary }, null, 2));
console.log('E2E OK: extension loaded, streamed a 5-step trace, rendered the verdict, exported a log.');
