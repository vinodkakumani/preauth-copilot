// Records the PreAuth Pilot demo video: the real unpacked extension in headless
// Chromium, staged at 1920x1080 with title / problem / architecture / end cards,
// captions, a cursor, and (with --voice) a Kokoro voiceover.
//
//   node scripts/demo-video/record.mjs --lines /tmp/preauth-lines.json
//   .venv/bin/python scripts/demo-video/narrate.py /tmp/preauth-lines.json /tmp/preauth-voice \
//       --model /tmp/kokoro-v1.0.onnx --voices /tmp/voices-v1.0.bin
//   node scripts/demo-video/record.mjs --voice /tmp/preauth-voice
//
// The five live runs are the exact records in logs/runs/. A small local HTTP
// endpoint replays those records as /api/check/stream; the extension itself is
// not modified, so the panel does exactly what it does in a real run.
//
// Needs: npm install (playwright-core + Chromium), ffmpeg (the recorder uses
// imageio-ffmpeg's binary from .venv if ffmpeg is not on PATH), and for
// narration: pip install kokoro-onnx soundfile + the two model files.
import { chromium } from 'playwright-core';
import { spawn, execFileSync } from 'node:child_process';
import fs from 'node:fs/promises';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '../..');
const W = 1920, H = 1080, FPS = 30;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const readJson = async (p) => JSON.parse(await fs.readFile(p, 'utf8'));

const { values: args } = parseArgs({ options: {
  out: { type: 'string', default: path.join(ROOT, 'docs/demo/preauth-pilot-demo.mp4') },
  lines: { type: 'string' },
  voice: { type: 'string' },
} });

// ── narration, one line per segment; the video holds each scene for its line ────────────────
const LINES = {
  title: "Prior authorization is how a health plan approves care before it happens. PreAuth Pilot checks whether that request is eligible — from the HL7 or X12 message your clinic already has — and shows the evidence.",
  problem: "Before the request goes out, the coordinator needs four answers: is coverage active on the service date; does this code need prior authorization, and what does it require; is the provider in network; and is an authorization already on file? Those answers come from a payer API. Not from the model.",
  live: "Here is an HL7 admission with a knee MRI order. I click Check eligibility.",
  parse: "First, the agent calls parse message. The parser reads the member ID, the service code, and the service date from the actual HL7 fields. That result goes back into the transcript, so the next call carries the whole history.",
  eligibility: "It checks eligibility. Coverage is active on the service date.",
  policy: "It looks up the prior authorization policy: this code needs approval — and the criteria and documents are right there.",
  network: "Then the provider network lookup: in network, tier one.",
  existing: "It checks for an existing authorization. One exists — but it is expired.",
  verdict: "The verdict is ready to submit. It also names the documents and the three business day turnaround. Every conclusion is backed by a tool result on screen.",
  export: "Every turn is kept. Copy the log or download the JSON to see the whole transcript: the prompts, the replies, every argument and result.",
  x12: "An X12 278 request can carry two service lines. The agent loops over both codes, and finds both active authorizations: one zero zero four two, and one zero zero four three. Already authorized. No further action.",
  error: "And when the member is not found, the tool returns an error and a hint. The agent does not substitute another member, or invent an answer. It ends at needs review.",
  arch: "Inside, the Chrome panel talks to a Fast API agent. Every turn, Gemini gets the whole transcript and replies in JSON: a thought and a tool call. Five custom tools call the payer API; failures come back as structured hints. Twenty six tests cover the parsers, the loop and the API.",
  end: "PreAuth Pilot. See the evidence, then submit the request. Code, tests and logs are on GitHub.",
};
if (args.lines) {
  await fs.writeFile(args.lines, JSON.stringify(LINES, null, 2));
  console.log(Object.entries(LINES).map(([k, v]) => `${k.padEnd(12)} ${v}`).join('\n'));
  process.exit(0);
}
const voiceMs = args.voice ? await readJson(path.join(args.voice, 'durations.json')) : {};
for (const id of Object.keys(LINES)) if (args.voice && !voiceMs[id]) throw new Error(`no voice clip for "${id}"; re-run narrate.py`);

// ── data: the recorded live runs + the five example messages ────────────────────────────────
const R = {
  ready: await readJson(path.join(ROOT, 'logs/runs/hl7-ready.json')),
  x12: await readJson(path.join(ROOT, 'logs/runs/x12-authorized.json')),
  error: await readJson(path.join(ROOT, 'logs/runs/hl7-unknown-member.json')),
};
const exampleIndex = await readJson(path.join(ROOT, 'examples/index.json'));
const examples = await Promise.all(exampleIndex.map(async (e) => ({
  ...e, text: await fs.readFile(path.join(ROOT, 'examples', e.file), 'utf8'),
})));
const manifest = await readJson(path.join(ROOT, 'extension/manifest.json'));

// ── a tiny replay server: /health, /api/examples, /api/check/stream ─────────────────────────
// A step is only sent when the film calls emitStep(), so the trace advances in time with
// the narration. Nothing in the extension knows the stream is a replay.
let activeRec = null;
let liveStream = null;
const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  const cors = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': 'POST, GET, OPTIONS' };
  if (req.method === 'OPTIONS') { res.writeHead(204, cors); res.end(); return; }
  if (req.method === 'GET' && url.pathname === '/health') {
    res.writeHead(200, { 'content-type': 'application/json', ...cors });
    res.end(JSON.stringify({ ok: true, service: 'preauth-pilot', model: activeRec?.model ?? 'gemini-3.1-flash-lite', llm_configured: true }));
    return;
  }
  if (req.method === 'GET' && url.pathname === '/api/examples') {
    res.writeHead(200, { 'content-type': 'application/json', ...cors });
    res.end(JSON.stringify(examples));
    return;
  }
  if (req.method === 'POST' && url.pathname === '/api/check/stream') {
    let body = '';
    req.on('data', (d) => { body += d; });
    req.on('end', () => {
      const rec = activeRec;
      if (!rec) { res.writeHead(500, cors); res.end('no recording selected'); return; }
      res.writeHead(200, { 'content-type': 'application/x-ndjson', 'cache-control': 'no-cache', ...cors });
      res.write(JSON.stringify({ type: 'start', run_id: rec.run_id, model: rec.model, max_iterations: rec.max_iterations }) + '\n');
      for (const note of rec.notes || []) res.write(JSON.stringify({ type: 'note', text: note }) + '\n');
      const stream = { rec, next: 0, res };
      liveStream = stream;
      res.on('close', () => { if (liveStream === stream) liveStream = null; });
    });
    return;
  }
  res.writeHead(404);
  res.end();
});
await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
const BASE = `http://127.0.0.1:${server.address().port}`;

async function waitForStream() {
  for (let i = 0; i < 200 && !liveStream; i++) await sleep(50);
  if (!liveStream) throw new Error('extension did not start a stream');
  return liveStream;
}
function emitStep() {
  if (!liveStream) throw new Error('no live stream to advance');
  const { rec, res } = liveStream;
  const step = rec.steps[liveStream.next];
  if (!step) throw new Error('all steps already sent');
  liveStream.next += 1;
  res.write(JSON.stringify({ type: 'step', ...step }) + '\n');
  return step;
}
function emitFinal() {
  if (!liveStream) throw new Error('no live stream to finish');
  const { rec, res } = liveStream;
  res.end(JSON.stringify({ type: 'final', verdict: rec.verdict, answer: rec.answer, thought: rec.final_thought, record: rec }) + '\n');
  liveStream = null;
}

// ── browser + capture: CDP screencast → constant 30 fps into ffmpeg ─────────────────────────
let FF = process.env.FFMPEG;
if (!FF) {
  try {
    FF = execFileSync(path.join(ROOT, '.venv/bin/python'), ['-c', 'import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())'], { encoding: 'utf8' }).trim();
  } catch {}
}
FF ||= 'ffmpeg';

const tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'preauth-demo-'));
const ctx = await chromium.launchPersistentContext(path.join(tmp, 'profile'), {
  channel: 'chromium', headless: true,
  viewport: { width: W, height: H }, deviceScaleFactor: 1,
  colorScheme: 'light', locale: 'en-US', timezoneId: 'Asia/Kolkata',
  args: ['--disable-extensions-except=' + path.join(ROOT, 'extension'), '--load-extension=' + path.join(ROOT, 'extension'),
    '--hide-scrollbars', '--font-render-hinting=none'],
});
let [sw] = ctx.serviceWorkers();
sw ??= await ctx.waitForEvent('serviceworker');
const extId = new URL(sw.url()).host;
await sw.evaluate((base) => chrome.storage.local.set({ preauthApiBase: base }), BASE);
const page = ctx.pages()[0] ?? await ctx.newPage();
const cdp = await ctx.newCDPSession(page);

await fs.mkdir(path.dirname(args.out), { recursive: true });
const ff = spawn(FF, ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-c:v', 'mjpeg', '-i', '-',
  '-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-pix_fmt', 'yuv420p', '-r', String(FPS),
  '-movflags', '+faststart', args.out], { stdio: ['pipe', 'inherit', 'inherit'] });
const ffDone = new Promise((res, rej) => ff.on('close', (c) => (c ? rej(new Error(`ffmpeg exited ${c}`)) : res())));
let last = null, written = 0, t0 = 0;
cdp.on('Page.screencastFrame', ({ data, sessionId }) => {
  last = Buffer.from(data, 'base64');
  cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {});
});
let castOn = false;
const startCast = async () => {
  if (castOn) return;
  castOn = true;
  await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 93, maxWidth: W, maxHeight: H, everyNthFrame: 1 });
};
const stopCast = async () => {
  if (!castOn) return;
  castOn = false;
  await cdp.send('Page.stopScreencast').catch(() => {});
};
let ticker;
function startClock() {
  t0 = performance.now();
  ticker = setInterval(() => {
    if (!last) return;
    const due = Math.floor(((performance.now() - t0) / 1000) * FPS);
    while (written < due) { ff.stdin.write(last); written++; }
  }, 1000 / FPS / 2);
}

// ── voice timing: seg(id) marks where line id starts in the video; hold() waits for it ─────
const cues = [];
let segAt = 0, segId = null;
function seg(id) { segId = id; segAt = performance.now(); cues.push({ id, t: (segAt - t0) / 1000 }); }
async function hold(ms, breath = 420) {
  const need = Math.max(ms, (voiceMs[segId] ?? 0) + breath);
  const left = need - (performance.now() - segAt);
  if (left > 0) await sleep(left);
}

// ── the side-panel stage ─────────────────────────────────────────────────────────────────────
const PANEL = { left: 62, top: 44, width: 560, height: 850, zoom: 1.16 };
const STAGE_CSS = `
  html { background: radial-gradient(1200px 800px at 14% 10%, rgba(13,110,110,.40) 0%, transparent 60%), radial-gradient(900px 700px at 90% 100%, rgba(18,83,97,.30) 0%, transparent 60%), #061211 !important; width: ${W}px; height: ${H}px; overflow: hidden; }
  body.__app { position: absolute; left: ${PANEL.left}px; top: ${PANEL.top}px; width: ${PANEL.width}px; height: ${PANEL.height}px; margin: 0; overflow-y: auto; border-radius: 18px; box-shadow: 0 30px 80px rgba(0,0,0,.55), 0 0 0 1px rgba(255,255,255,.07); }
  body.__app::-webkit-scrollbar { display: none; }
  .__cap { position: fixed; left: 790px; top: 0; height: ${H}px; width: 1080px; display: flex; flex-direction: column; justify-content: center; font-family: Inter, system-ui, sans-serif; color: #f2f8f7; -webkit-font-smoothing: antialiased; z-index: 99; }
  .__cap .__e { font-size: 20px; font-weight: 650; letter-spacing: .14em; text-transform: uppercase; color: #5eead4; margin: 0 0 18px; }
  .__cap .__t { font-size: 57px; line-height: 1.07; letter-spacing: -.03em; font-weight: 740; margin: 0; }
  .__cap .__s { font-size: 27px; line-height: 1.45; color: #9bb3b0; margin: 24px 0 0; }
  .__cap > div { transition: opacity .45s ease, transform .45s ease; }
  .__cap > div.out { opacity: 0; transform: translateY(14px); }
  .__cursor { position: fixed; left: 0; top: 0; z-index: 100; pointer-events: none; transition: transform .75s cubic-bezier(.45,.05,.2,1); filter: drop-shadow(0 2px 3px rgba(0,0,0,.45)); }
  .__cursor .r { position: absolute; left: -16px; top: -16px; width: 32px; height: 32px; border-radius: 50%; border: 3px solid #5eead4; opacity: 0; }
  .__cursor .r.go { animation: __ring .5s ease-out; }
  @keyframes __ring { from { opacity: 1; transform: scale(.4); } to { opacity: 0; transform: scale(1.6); } }
  .__fade { position: fixed; inset: 0; background: #061211; z-index: 101; pointer-events: none; transition: opacity .5s ease; }
  .step, #verdictCard { scroll-margin-top: 76px; }
`;
const CURSOR_SVG = '<svg width="30" height="38" viewBox="0 0 30 38"><path d="M2 2 L2 30 L9.5 23 L14.5 35 L19.5 33 L14.5 21.5 L25 21.5 Z" fill="#fff" stroke="#111" stroke-width="2" stroke-linejoin="round"/></svg>';
let cursor = { x: W / 2, y: H + 40 };

async function addPanelStage() {
  await page.addStyleTag({ content: STAGE_CSS });
  await page.evaluate(({ svg, cursor }) => {
    document.body.classList.add('__app');
    document.body.style.zoom = String(1.16);
    const html = document.documentElement;
    const cap = Object.assign(document.createElement('div'), { className: '__cap' });
    cap.innerHTML = '<div class="out"><p class="__e"></p><p class="__t"></p><p class="__s"></p></div>';
    const cur = Object.assign(document.createElement('div'), { className: '__cursor' });
    cur.innerHTML = svg + '<div class="r"></div>';
    cur.style.transition = 'none';
    cur.style.transform = `translate(${cursor.x}px, ${cursor.y}px)`;
    const fade = Object.assign(document.createElement('div'), { className: '__fade' });
    html.append(cap, cur, fade);
    requestAnimationFrame(() => { cur.style.transition = ''; fade.style.opacity = '0'; });
  }, { svg: CURSOR_SVG, cursor });
  await sleep(350);
}

async function caption(e, t, s) {
  await page.evaluate(() => document.querySelector('.__cap > div').classList.add('out'));
  await sleep(420);
  await page.evaluate(([e, t, s]) => {
    const d = document.querySelector('.__cap > div');
    d.querySelector('.__e').textContent = e;
    d.querySelector('.__t').textContent = t;
    d.querySelector('.__s').textContent = s;
    d.classList.remove('out');
  }, [e, t, s]);
  await sleep(450);
}

async function moveTo(locator, { dx = 0.5, dy = 0.5 } = {}) {
  const b = await locator.boundingBox();
  if (!b) throw new Error('no bounding box');
  const x = b.x + b.width * dx, y = b.y + b.height * dy;
  cursor = { x, y };
  await page.evaluate(({ x, y }) => { document.querySelector('.__cursor').style.transform = `translate(${x}px, ${y}px)`; }, { x, y });
  await page.mouse.move(x, y, { steps: 10 });
  await sleep(500);
}
async function click(locator) {
  await moveTo(locator);
  await page.evaluate(() => { const r = document.querySelector('.__cursor .r'); r.classList.remove('go'); void r.offsetWidth; r.classList.add('go'); });
  await locator.evaluate((el) => el.click());
  await sleep(250);
}
async function glow(locator, on = true) {
  await locator.evaluate((el, on) => el.classList.toggle('__glow', on), on);
}

async function fadeOut() {
  await page.evaluate(() => {
    const f = document.createElement('div');
    f.style.cssText = 'position:fixed;inset:0;background:#061211;z-index:101;transition:opacity .5s;opacity:0';
    document.documentElement.appendChild(f);
    requestAnimationFrame(() => { f.style.opacity = '1'; });
  });
  await sleep(600);
}

async function go(url) {
  await stopCast();
  await page.goto(url, { waitUntil: 'load' });
  await page.evaluate(() => document.fonts.ready);
  await startCast();
}

const card = (scene) => `${pathToFileURL(path.join(HERE, 'stage.html'))}?scene=${scene}&data=${encodeURIComponent(JSON.stringify({ version: manifest.version.split('.').slice(0, 2).join('.') }))}`;
const panelURL = `chrome-extension://${extId}/sidepanel.html`;

async function openPanel() {
  await stopCast();
  await page.goto(panelURL, { waitUntil: 'load' });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForFunction(() => document.querySelector('#connText')?.textContent.includes('server online'), null, { timeout: 15000 });
  await page.waitForFunction(() => (document.querySelector('#message')?.value || '').length > 100, null, { timeout: 15000 });
  await addPanelStage();
  await startCast();
  await sleep(250);
}
async function scrollTop() {
  await page.evaluate(() => { document.body.scrollTo({ top: 0, behavior: 'instant' }); });
  await sleep(400);
}
async function scrollTo(selector, block = 'start') {
  await page.evaluate(([selector, block]) => {
    const el = document.querySelector(selector);
    if (el) el.scrollIntoView({ behavior: 'smooth', block });
  }, [selector, block]);
  await sleep(900);
}
async function scrollToStep(i) {
  await page.evaluate((i) => {
    const el = document.querySelectorAll('#steps .step')[i];
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, i);
  await sleep(900);
}
async function waitSteps(n) {
  await page.waitForFunction((n) => document.querySelectorAll('#steps .step').length >= n, n, { timeout: 5000 });
}
async function waitVerdict(word) {
  await page.waitForFunction((word) => document.querySelector('#verdictBadge')?.textContent === word, word, { timeout: 5000 });
  await sleep(350);
}

// ── the film ─────────────────────────────────────────────────────────────────────────────────
await go(card('title'));
startClock();
seg('title');
await hold(5200, 600);
await fadeOut();

await go(card('problem'));
seg('problem');
await hold(9000, 500);
await fadeOut();

// 1) the clean HL7 run — each step appears in time with the narration
activeRec = R.ready;
await openPanel();
await caption('Live · HL7 v2', 'A message you already have.', 'Admission · knee MRI · CPT 73721 · service date 2027-01-15');
seg('live');
await sleep(350);
await click(page.locator('#run'));
await waitForStream();
emitStep();
await waitSteps(1);
await hold(500, 420);

await caption('Step 1 · parse_message', 'Reads the message. Doesn\'t guess.', 'Member MEM558273 · CPT 73721 · 2027-01-15 — from the real HL7 field positions.');
seg('parse');
await scrollToStep(0);
await hold(3000, 420);

await caption('Step 2 · check_eligibility', 'Coverage is active.', 'Apex Choice PPO · active on 2027-01-15 · no referral required.');
seg('eligibility');
emitStep();
await waitSteps(2);
await scrollToStep(1);
await hold(1500, 420);

await caption('Step 3 · get_prior_auth_policy', 'Prior authorization is required.', 'CPT 73721 · criteria, documents and a 3-business-day turnaround.');
seg('policy');
emitStep();
await waitSteps(3);
await scrollToStep(2);
await hold(2000, 420);

await caption('Step 4 · check_provider_network', 'The provider is in network.', 'NPI 1234567893 · Apex Choice PPO Network · Tier 1.');
seg('network');
emitStep();
await waitSteps(4);
await scrollToStep(3);
await hold(1500, 420);

await caption('Step 5 · find_existing_authorization', 'An authorization exists — expired.', 'Not valid on 2027-01-15 — so it is not an active approval on file.');
seg('existing');
emitStep();
await waitSteps(5);
await scrollToStep(4);
await hold(1500, 420);

emitFinal();
await waitVerdict('READY_TO_SUBMIT');
await caption('Verdict', 'READY_TO_SUBMIT', 'Submit 73721 with the required documentation · 3 business days · every claim tied to a tool result.');
seg('verdict');
await scrollTo('#verdictCard', 'start');
await hold(2500, 420);

await caption('Every turn is kept', 'Copy the log. Download the JSON.', 'The system prompt, every reply, every argument and result — one transcript.');
seg('export');
await scrollTo('#downloadLog', 'center');
await hold(2000, 420);
await fadeOut();

// 2) an X12 278 with two service lines
activeRec = R.x12;
await openPanel();
await page.selectOption('#example', 'x12-authorized');
await caption('X12 278 · two service lines', 'Two codes. Two authorizations.', 'Member MEM884210 · CPT 72148 and 72158 · service date 2027-01-15');
seg('x12');
await click(page.locator('#run'));
await waitForStream();
for (let i = 0; i < 7; i++) { emitStep(); await sleep(180); }
await waitSteps(7);
await sleep(400);
emitFinal();
await waitVerdict('ALREADY_AUTHORIZED');
await caption('Verdict', 'ALREADY_AUTHORIZED', 'AUTH-PA-10042 for 72148 · AUTH-PA-10043 for 72158 · no further action.');
await scrollTo('#verdictCard', 'start');
await hold(2500, 420);
await fadeOut();

// 3) the error path: unknown member → tool error → NEEDS_REVIEW
activeRec = R.error;
await openPanel();
await page.selectOption('#example', 'hl7-unknown-member');
await caption('The error path', 'A missing member. No invented answer.', 'check_eligibility → member not found → hint → NEEDS_REVIEW');
seg('error');
await click(page.locator('#run'));
await waitForStream();
emitStep();
await waitSteps(1);
await sleep(350);
emitStep();
await waitSteps(2);
await scrollToStep(1);
await sleep(300);
await hold(2000, 420);
emitFinal();
await waitVerdict('NEEDS_REVIEW');
await caption('Verdict', 'NEEDS_REVIEW', 'A human should check the member ID. The agent did not substitute another member.');
await scrollTo('#verdictCard', 'start');
await hold(2000, 420);
await fadeOut();

// 4) how it works, then end card
await go(card('arch'));
seg('arch');
await hold(9000, 500);
await fadeOut();

await go(card('end'));
seg('end');
await hold(4000, 1400);
await fadeOut();

// ── finish: finalise video, thumbnail, then mux the voiceover ───────────────────────────────
clearInterval(ticker);
ff.stdin.end();
await ffDone;
await stopCast();
await page.goto(card('title'), { waitUntil: 'load' });
await sleep(3000);
await page.screenshot({ path: args.out.replace(/\.mp4$/, '') + '-thumbnail.png' });
await ctx.close();
server.close();
await fs.rm(tmp, { recursive: true, force: true });

if (args.voice) {
  const silent = args.out.replace(/\.mp4$/, '.silent.mp4');
  await fs.rename(args.out, silent);
  const ins = cues.flatMap((c) => ['-i', path.join(args.voice, `${c.id}.wav`)]);
  const delays = cues.map((c, i) => `[${i + 1}:a]adelay=${Math.round(c.t * 1000)}:all=1[a${i}]`).join(';');
  const mix = `${delays};${cues.map((_, i) => `[a${i}]`).join('')}amix=inputs=${cues.length}:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,apad[a]`;
  await new Promise((resolve, reject) => {
    spawn(FF, ['-y', '-loglevel', 'error', '-i', silent, ...ins,
      '-filter_complex', mix, '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
      '-shortest', '-movflags', '+faststart', args.out], { stdio: 'inherit' })
      .on('close', (code) => (code ? reject(new Error(`ffmpeg mux exited ${code}`)) : resolve()));
  });
  await fs.rm(silent);
}

console.log(`${args.out}  ${(written / FPS).toFixed(1)} s  ${written} frames`);
console.log(cues.map((c) => `${c.t.toFixed(1).padStart(6)}s  ${c.id}`).join('\n'));
