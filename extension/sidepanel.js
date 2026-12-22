'use strict';

const DEFAULT_BASE = 'http://127.0.0.1:8000';
const STORAGE_KEY = 'preauthApiBase';
const MAX_ITERATIONS = 12;

const VERDICT_META = {
  READY_TO_SUBMIT: { tone: 'good', title: 'Eligible to request prior authorization' },
  NO_PRIOR_AUTH_NEEDED: { tone: 'info', title: 'No prior authorization needed' },
  ALREADY_AUTHORIZED: { tone: 'info', title: 'Already authorized' },
  NOT_ELIGIBLE: { tone: 'bad', title: 'Not eligible' },
  NEEDS_REVIEW: { tone: 'warn', title: 'Needs review' },
};

const $ = (id) => document.getElementById(id);

let apiBase = DEFAULT_BASE;
let examples = [];
let running = false;
let abortController = null;
let runToken = 0;
let timerId = null;
let startedAt = 0;
let state = { steps: [], notes: [], record: null };

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function apiUrl(path) {
  return apiBase.replace(/\/+$/, '') + path;
}

async function getJson(path, timeoutMs = 5000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(apiUrl(path), { signal: controller.signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

// ------------------------------------------------------------------ connection

function setConn(kind, text) {
  $('conn').dataset.state = kind;
  $('connText').textContent = text;
}

async function refreshHealth() {
  setConn('checking', 'connecting');
  try {
    const health = await getJson('/health', 3000);
    if (!health || !health.ok) throw new Error('unhealthy');
    $('conn').title = `${health.service} · ${health.model}` + (health.llm_configured ? '' : ' · GEMINI_API_KEY missing');
    if (health.llm_configured) setConn('ok', 'server online');
    else setConn('bad', 'server · no key');
    return true;
  } catch {
    setConn('bad', 'server offline');
    $('conn').title = `No response from ${apiBase}`;
    return false;
  }
}

async function onConnClick() {
  const ok = await refreshHealth();
  if (ok) {
    hideBanner();
    if (!examples.length) await loadExamples();
  }
}

// ------------------------------------------------------------------ examples / input

function setMessage(text) {
  $('message').value = text;
  updateInputMeta();
}

function updateInputMeta() {
  const value = $('message').value;
  $('charCount').textContent = `${value.length.toLocaleString()} chars`;
  const start = value.trimStart();
  const chip = $('formatChip');
  if (start.startsWith('MSH')) {
    chip.hidden = false;
    chip.textContent = 'HL7 v2';
    chip.dataset.format = 'hl7';
  } else if (start.startsWith('ISA')) {
    chip.hidden = false;
    chip.textContent = 'X12 278';
    chip.dataset.format = 'x12';
  } else {
    chip.hidden = true;
  }
}

async function loadExamples() {
  const select = $('example');
  try {
    const list = await getJson('/api/examples', 5000);
    examples = Array.isArray(list) ? list : [];
    select.replaceChildren(make('option', null, 'Choose an example…'));
    select.firstElementChild.value = '';
    for (const item of examples) {
      const option = make('option', null, item.label);
      option.value = item.id;
      select.append(option);
    }
    if (examples.length) {
      select.value = examples[0].id;
      setMessage(examples[0].text);
    }
  } catch {
    examples = [];
    select.replaceChildren(make('option', null, 'Examples unavailable — is the server running?'));
    select.firstElementChild.value = '';
  }
}

function onExampleChange() {
  const found = examples.find((item) => item.id === $('example').value);
  if (found) setMessage(found.text);
}

// ------------------------------------------------------------------ output helpers

function hideBanner() {
  const banner = $('banner');
  banner.hidden = true;
  banner.textContent = '';
}

function setBanner(message, kind = 'error') {
  const banner = $('banner');
  banner.hidden = false;
  banner.className = kind === 'info' ? 'banner info' : 'banner';
  banner.textContent = message;
}

function resetOutput() {
  state = { steps: [], notes: [], record: null };
  $('result').hidden = true;
  $('verdictCard').hidden = true;
  $('steps').replaceChildren();
  $('notes').replaceChildren();
  $('notes').hidden = true;
  $('traceCount').textContent = '';
  $('copyLog').disabled = true;
  $('downloadLog').disabled = true;
  hideBanner();
}

function setBusy(isBusy) {
  running = isBusy;
  $('run').disabled = isBusy;
  $('clear').textContent = isBusy ? 'Cancel' : 'Clear';
  $('example').disabled = isBusy;
  $('saveBase').disabled = isBusy;
}

function showProgress(main, sub) {
  $('progress').hidden = false;
  $('progressMain').textContent = main;
  $('progressSub').textContent = sub || '';
}

function hideProgress() {
  $('progress').hidden = true;
}

function startTimer() {
  startedAt = performance.now();
  $('elapsed').textContent = '0s';
  clearInterval(timerId);
  timerId = setInterval(() => {
    $('elapsed').textContent = `${Math.round((performance.now() - startedAt) / 1000)}s`;
  }, 500);
}

function stopTimer() {
  clearInterval(timerId);
  timerId = null;
}

// ------------------------------------------------------------------ trace rendering

function shortText(value, max = 230) {
  const text = String(value);
  return text.length > max ? text.slice(0, max - 1) + '…' : text;
}

function argPreview(step) {
  const args = step.tool_arguments || {};
  if (step.tool_name === 'parse_message' && typeof args.raw_message === 'string') {
    const first = args.raw_message.trim().split(/\r?\n/)[0] || '';
    const shown = shortText(first.replace(/\s+/g, ' '), 70);
    return `{"raw_message": "${shown.replaceAll('"', '\\"')}…" (${args.raw_message.length} chars)}`;
  }
  return shortText(JSON.stringify(args), 260);
}

function resultSummary(step) {
  const result = step.tool_result || {};
  if (!result.ok) {
    let text = result.error || 'Tool failed';
    if (result.hint) text += ` — ${result.hint}`;
    return text;
  }
  const d = result.data || {};
  let text;
  switch (step.tool_name) {
    case 'parse_message':
      text = `${d.format || 'message'} · member ${d.member_id || '—'} · ${(d.service_codes || []).join(', ') || 'no service'} · ${d.service_date || 'no date'}`;
      if (d.warnings && d.warnings.length) text += ` · ${d.warnings.length} warning(s)`;
      break;
    case 'check_eligibility':
      text = `${d.coverage_status} · ${d.plan_name} (${d.plan_type}) · ${d.coverage_start} → ${d.coverage_end}`;
      if (d.reason) text += ` · ${d.reason}`;
      break;
    case 'get_prior_auth_policy':
      text = `${d.description || d.service_code} · covered: ${d.covered ? 'yes' : 'no'} · prior auth: ${d.prior_auth_required ? 'required' : 'not required'} · ${d.turnaround_business_days} business days`;
      break;
    case 'check_provider_network':
      text = `${d.in_network ? 'In network' : 'Out of network'} · ${d.network_name} · ${d.tier}`;
      break;
    case 'find_existing_authorization':
      text = d.found
        ? `Found ${d.authorization.authorization_number} (${d.authorization.status}, ${d.authorization.valid_from} → ${d.authorization.valid_through})`
        : (d.message || 'No active authorization found');
      break;
    default:
      text = shortText(JSON.stringify(d), 260);
  }
  if (step.tool_name === 'parse_message' && d.warnings && d.warnings.length) {
    text += ` · ${d.warnings[0]}`;
  }
  return text;
}

function jsonPre(obj) {
  const pre = make('pre', 'json');
  pre.textContent = JSON.stringify(obj, null, 2);
  return pre;
}

function appendStepCard(step) {
  const ok = Boolean(step.tool_result && step.tool_result.ok);
  const li = make('li', 'step');

  const head = make('div', 'step-head');
  head.append(make('span', 'step-index', String(step.index).padStart(2, '0')));
  head.append(make('span', 'step-tool', step.tool_name));
  head.append(make('span', 'step-status' + (ok ? '' : ' bad'), ok ? 'ok' : 'error'));
  li.append(head);

  const thought = make('p', 'thought', step.thought || '(no thought stated)');
  if (!step.thought) thought.classList.add('muted');
  li.append(thought);

  const call = make('div', 'io');
  call.append(make('span', 'io-kind', 'CALL'));
  call.append(make('span', 'io-value', argPreview(step)));
  li.append(call);

  const resultLine = make('div', 'io' + (ok ? '' : ' error'));
  resultLine.append(make('span', 'io-kind', 'RESULT'));
  resultLine.append(make('span', 'io-value', resultSummary(step)));
  li.append(resultLine);

  const details = make('details');
  details.append(make('summary', null, 'Full arguments and result (JSON)'));
  details.append(jsonPre({ tool_arguments: step.tool_arguments, tool_result: step.tool_result }));
  li.append(details);

  $('steps').append(li);
}

function renderTrace(record) {
  const steps = record.steps || [];
  $('steps').replaceChildren();
  for (const step of steps) appendStepCard(step);
  $('traceCount').textContent = `${steps.length} tool calls`;
  renderNotes(record.notes || []);
  $('result').hidden = false;
  $('copyLog').disabled = false;
  $('downloadLog').disabled = false;
}

function renderNotes(notes) {
  const box = $('notes');
  box.replaceChildren();
  if (!notes || !notes.length) {
    box.hidden = true;
    return;
  }
  for (const note of notes) box.append(make('p', null, `↻ ${note}`));
  box.hidden = false;
}

function showVerdict(record) {
  const meta = VERDICT_META[record.verdict] || { tone: 'neutral', title: record.verdict || 'Result' };
  const card = $('verdictCard');
  card.hidden = false;
  card.dataset.tone = meta.tone;
  $('verdictBadge').textContent = record.verdict;
  $('verdictBadge').dataset.tone = meta.tone;
  $('verdictTitle').textContent = meta.title;
  $('answer').textContent = record.answer || '';
  $('verdictMeta').textContent =
    `${record.llm_calls} LLM calls · ${(record.steps || []).length} tool calls · ` +
    `${(record.duration_ms / 1000).toFixed(1)} s · ${record.model} · run ${record.run_id}`;
}

// ------------------------------------------------------------------ the run

function handleEvent(ev) {
  switch (ev.type) {
    case 'start':
      $('progressSub').textContent = `${ev.model} · up to ${ev.max_iterations} turns`;
      break;
    case 'note':
      state.notes.push(ev.text);
      $('progressSub').textContent = ev.text;
      break;
    case 'step':
      state.steps.push(ev);
      appendStepCard(ev);
      $('result').hidden = false;
      $('traceCount').textContent = `${state.steps.length} tool calls`;
      $('progressMain').textContent = `Step ${ev.index} complete — thinking…`;
      $('progressSub').textContent = `${ev.tool_name} → ${ev.tool_result && ev.tool_result.ok ? 'ok' : 'error (sent back to the model)'}`;
      break;
    case 'final': {
      const record = ev.record;
      state.record = record;
      state.steps = record.steps;
      state.notes = record.notes || [];
      renderTrace(record);
      showVerdict(record);
      break;
    }
    case 'error': {
      if (ev.record) {
        state.record = ev.record;
        state.steps = ev.record.steps || state.steps;
        state.notes = ev.record.notes || state.notes;
        if (state.steps.length) renderTrace({ ...ev.record, notes: state.notes });
      }
      setBanner(ev.error || 'The agent run failed.');
      break;
    }
  }
}

function isAbort(err) {
  return err && (err.name === 'AbortError' || err.code === 20);
}

async function runCheck() {
  const message = $('message').value.trim();
  hideBanner();
  if (!message) {
    setBanner('Paste an HL7 v2 or X12 278 message first — or load an example.');
    $('message').focus();
    return;
  }
  if (running) return;

  resetOutput();
  setBusy(true);
  const token = ++runToken;
  abortController = new AbortController();
  startTimer();
  showProgress('Thinking…', 'sending the message to the agent');

  try {
    const response = await fetch(apiUrl('/api/check/stream'), {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ message, max_iterations: MAX_ITERATIONS }),
      signal: abortController.signal,
    });

    if (!response.ok) {
      let detail = '';
      try {
        const body = await response.json();
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || body);
      } catch {}
      throw new Error(`Agent server returned HTTP ${response.status}. ${detail}`);
    }
    if (!response.body) throw new Error('This browser did not expose a readable response stream.');

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let terminal = false;

    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      if (token !== runToken) return;
      buffer += decoder.decode(value, { stream: true });
      let newline;
      while ((newline = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, newline).trim();
        buffer = buffer.slice(newline + 1);
        if (!line) continue;
        let ev;
        try { ev = JSON.parse(line); } catch { continue; }
        if (token !== runToken) return;
        if (ev.type === 'final' || ev.type === 'error') terminal = true;
        handleEvent(ev);
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) {
      try {
        const ev = JSON.parse(buffer.trim());
        if (ev.type === 'final' || ev.type === 'error') terminal = true;
        if (token === runToken) handleEvent(ev);
      } catch {}
    }
    if (!terminal && token === runToken) {
      setBanner('The agent stream ended without a final result. Check the server log and try again.');
    }
  } catch (err) {
    if (isAbort(err) || token !== runToken) return;
    if (err instanceof TypeError) {
      setBanner(`Cannot reach the local agent server at ${apiBase}. Is it running? Start it with: .venv/bin/python server.py`);
    } else {
      setBanner(err && err.message ? err.message : String(err));
    }
    refreshHealth();
  } finally {
    if (token === runToken) {
      stopTimer();
      hideProgress();
      setBusy(false);
      abortController = null;
    }
  }
}

function clearAll() {
  if (running) {
    runToken += 1;
    if (abortController) abortController.abort();
    stopTimer();
    hideProgress();
    setBusy(false);
  }
  resetOutput();
  $('message').value = '';
  $('example').value = '';
  updateInputMeta();
  hideBanner();
}

// ------------------------------------------------------------------ log export / settings

function buildLogText(record) {
  const lines = [
    `PreAuth Pilot run ${record.run_id}`,
    `created_at: ${record.created_at}`,
    `model: ${record.model}`,
    `verdict: ${record.verdict}`,
    `llm_calls: ${record.llm_calls} | tool_calls: ${(record.steps || []).length} | duration_ms: ${record.duration_ms}`,
    '',
    '=== USER MESSAGE ===',
    record.input,
    '',
    '=== AGENT TRACE ===',
  ];
  for (const step of record.steps || []) {
    lines.push(
      '',
      `STEP ${step.index} · ${step.tool_name}`,
      `thought: ${step.thought}`,
      `arguments: ${JSON.stringify(step.tool_arguments)}`,
      `result: ${JSON.stringify(step.tool_result)}`
    );
  }
  if ((record.notes || []).length) {
    lines.push('', '=== RECOVERY NOTES ===', ...record.notes.map((n) => `- ${n}`));
  }
  lines.push(
    '',
    '=== FINAL ===',
    `thought: ${record.final_thought || ''}`,
    `verdict: ${record.verdict}`,
    record.answer,
    '',
    '=== FULL TRANSCRIPT (messages sent to the model) ===',
    JSON.stringify(record.transcript, null, 2)
  );
  return lines.join('\n');
}

async function copyLog() {
  if (!state.record) return;
  const button = $('copyLog');
  try {
    await navigator.clipboard.writeText(buildLogText(state.record));
    const old = button.textContent;
    button.textContent = 'Copied ✓';
    setTimeout(() => { button.textContent = old; }, 1500);
  } catch (err) {
    setBanner(`Copy failed: ${err.message || err}`);
  }
}

function downloadLog() {
  if (!state.record) return;
  const record = state.record;
  const blob = new Blob([JSON.stringify(record, null, 2) + '\n'], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `preauth-${(record.verdict || 'run').toLowerCase()}-${record.run_id}.json`;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function saveBase() {
  const value = $('apiBase').value.trim().replace(/\/+$/, '');
  try {
    const url = new URL(value);
    if (!['http:', 'https:'].includes(url.protocol) || !['127.0.0.1', 'localhost'].includes(url.hostname)) {
      throw new Error('use a localhost URL');
    }
    apiBase = value;
    await chrome.storage.local.set({ [STORAGE_KEY]: apiBase });
    hideBanner();
    const ok = await refreshHealth();
    if (ok) {
      await loadExamples();
    } else {
      setBanner(`Cannot reach ${apiBase}. Is the server running?`);
    }
  } catch (err) {
    setBanner(`Server URL must be a localhost address such as ${DEFAULT_BASE}. (${err.message || err})`);
  }
}

// ------------------------------------------------------------------ init

async function init() {
  try {
    const stored = await chrome.storage.local.get(STORAGE_KEY);
    if (stored && stored[STORAGE_KEY]) apiBase = stored[STORAGE_KEY];
  } catch {}
  $('apiBase').value = apiBase;

  $('message').addEventListener('input', updateInputMeta);
  $('example').addEventListener('change', onExampleChange);
  $('run').addEventListener('click', runCheck);
  $('clear').addEventListener('click', clearAll);
  $('conn').addEventListener('click', onConnClick);
  $('saveBase').addEventListener('click', saveBase);
  $('copyLog').addEventListener('click', copyLog);
  $('downloadLog').addEventListener('click', downloadLog);

  resetOutput();
  updateInputMeta();
  const online = await refreshHealth();
  if (online) await loadExamples();
  else setBanner(`Cannot reach the local agent server at ${apiBase}. Start it from the project root with: .venv/bin/python server.py`);
}

init();
