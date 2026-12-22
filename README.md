# PreAuth Pilot

**Prior-auth eligibility checks that show their work.**

Paste an HL7 v2 or X12 278 message. PreAuth Pilot's agent reads it, runs the
payer checks it needs, and tells you whether the prior-authorization request
is ready to submit — showing every thought, tool call and result.

<img src="docs/screenshots/02-result.png" width="430" alt="PreAuth Pilot side panel: READY_TO_SUBMIT verdict and a five-step agent trace">

## Why this needs an agent

An LLM can read a message, but it cannot know whether that member's coverage is
active on the service date, whether the CPT code needs prior authorization,
whether the provider is in-network, or whether an authorization already exists.
Those answers come from a payer API. The agent decides which check to run next
from the last result and assembles a verdict from the evidence.

The model never parses the message itself: `parse_message` does that with real
HL7 field positions. The other four tools call the simulated payer API
(`/mock-api/...`) over HTTP. All data is synthetic — no PHI.

## Run it

Requires Python 3.12+ and a free Gemini API key (`https://aistudio.google.com/apikey`).

```sh
cd preauth-copilot
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env          # add GEMINI_API_KEY
.venv/bin/python server.py    # http://127.0.0.1:8000
```

Then in Chrome: `chrome://extensions` → Developer mode → **Load unpacked** →
select the `extension/` folder → pin **PreAuth Pilot** → click its icon. The
side panel opens. Pick an example and press **Check eligibility**.

The server URL is editable under **Server connection** (localhost only). If
port 8000 is busy: `PREAUTH_PORT=8001 .venv/bin/python server.py`, then set the
panel URL to `http://127.0.0.1:8001`.

Free-tier Gemini allows 15 requests/minute. A run takes 6–8 LLM calls; the
client retries a 429 after the delay Gemini reports, so the first run can take
a minute or two. A paid key is much faster.

## What the agent does

```
side panel ──POST /api/check/stream (NDJSON)──▶ FastAPI (server.py)
                                                     │
                                  agent/loop.py ─────┤
                                     │  full transcript each turn
                                     ▼
                                  Gemini (JSON mode)
                                     │ {thought, tool_name, tool_arguments} | {verdict, answer}
                                     ▼
                                  agent/tools.py
                                     ▼
                                  /mock-api/... (mock_api/router.py → data/*.json)
```

Each of the five tools returns `{"ok": true, "data": ...}` or
`{"ok": false, "error": "...", "hint": "..."}`. A failure is appended to the
transcript and the model gets another turn to correct itself — for example the
unknown-member log shows the eligibility lookup failing and the model ending
in `NEEDS_REVIEW` instead of inventing an answer.

The loop (`agent/loop.py`) is deliberately small:

1. messages = `[system prompt, user message with the raw HL7/X12]`.
2. Call the LLM with **the entire messages array rendered as one prompt** —
   system, user, previous assistant replies, previous tool results. Nothing is
   summarised or trimmed. (See `render_prompt()` and its test.)
3. Parse the reply as JSON. A `tool_name` calls that tool and appends its result;
   a `verdict` ends the loop. Invalid JSON or a missing verdict gets a
   correction message and another turn (max 12).
4. Every turn — the model's `thought`, tool name, arguments and result — is
   streamed to the panel immediately, not just the final answer.

The five verdicts are `READY_TO_SUBMIT`, `NO_PRIOR_AUTH_NEEDED`,
`ALREADY_AUTHORIZED`, `NOT_ELIGIBLE` and `NEEDS_REVIEW`. Their rules and the
checklist are in `agent/prompts.py`.

## The five tools

| Tool | Arguments | Result |
|---|---|---|
| `parse_message` | `raw_message` | Detect HL7 v2 / X12 278; normalise `member_id`, `payer_id`, `provider.npi`, `services`, `service_codes`, `service_date`, `warnings`. |
| `check_eligibility` | `member_id`, `service_date` | `coverage_status` ACTIVE/INACTIVE, plan name/type, coverage dates, referral flag. |
| `get_prior_auth_policy` | `payer_id`, `service_code` | `covered`, `prior_auth_required`, clinical criteria, required documents, turnaround days. |
| `check_provider_network` | `provider_npi`, `payer_id` | `in_network`, network name, tier. |
| `find_existing_authorization` | `member_id`, `service_code`, `service_date` | `found` + `authorization_number`, status and validity dates. |

Every tool has a name, a description, an actual JSON Schema for its arguments
and a described return shape in `agent/tools.py`. `call_tool()` validates the
schema before invoking the function and never throws to the loop: unknown
tools, missing/unexpected/wrong-type arguments, unknown members, unknown
codes, unknown NPIs, bad dates and connection errors all come back as
`ok:false` with a useful `hint`, e.g.

```
check_eligibility is missing required argument(s): service_date.
hint: check_eligibility takes: member_id, service_date. See the Arguments schema above.
```

## Examples and the tools each used

All five are **live Gemini 3.1 Flash-Lite runs** recorded with
`scripts/record_examples.py`. The logs contain the full system prompt and user
message, every raw LLM reply, every tool argument/result and the final answer.
Raw records with timings are in [`logs/runs/`](logs/runs/).

| # | Example | Verdict | Tools the agent used | Log |
|---|---|---|---|---|
| 1 | [HL7 · MRI knee](examples/01-hl7-ready-to-submit.hl7) | `READY_TO_SUBMIT` | `parse_message`, `check_eligibility`, `get_prior_auth_policy`, `check_provider_network`, `find_existing_authorization` | [hl7-ready.md](logs/hl7-ready.md) |
| 2 | [X12 278 · two lumbar MRIs](examples/02-x12-already-authorized.x12) | `ALREADY_AUTHORIZED` | `parse_message`, `check_eligibility`, `check_provider_network`, `get_prior_auth_policy` ×2, `find_existing_authorization` ×2 | [x12-authorized.md](logs/x12-authorized.md) |
| 3 | [HL7 · coverage expired](examples/03-hl7-inactive-coverage.hl7) | `NOT_ELIGIBLE` | `parse_message`, `check_eligibility` (stopped at inactive coverage) | [hl7-inactive.md](logs/hl7-inactive.md) |
| 4 | [HL7 · unknown member](examples/04-hl7-unknown-member.hl7) | `NEEDS_REVIEW` | `parse_message`, `check_eligibility` (tool error → hint → no invented member) | [hl7-unknown-member.md](logs/hl7-unknown-member.md) |
| 5 | [HL7 · office visit](examples/05-hl7-no-prior-auth-needed.hl7) | `NO_PRIOR_AUTH_NEEDED` | `parse_message`, `check_eligibility`, `get_prior_auth_policy`, `check_provider_network` | [hl7-no-prior-auth.md](logs/hl7-no-prior-auth.md) |

Example 2 shows multi-service looping: the agent checks two CPT codes, and
quotes the two existing authorizations by number. Example 4 is the error path:
the member ID from the message is not found, the `check_eligibility` hint says
not to substitute another member, and the agent finishes `NEEDS_REVIEW`.

## Repository map

```
extension/            Chrome MV3 side panel (plain HTML/CSS/JS, no build step)
server.py             FastAPI: /api/check, /api/check/stream, /api/examples, /health
agent/loop.py         transcript loop, JSON reply parsing, events/record
agent/prompts.py      system prompt, checklist, verdict definitions
agent/tools.py        TOOL_SPECS (name, description, JSON Schema) + call_tool()
agent/parsers.py      deterministic HL7 v2 and X12 278 parsers
mock_api/router.py    simulated payer eligibility / policy / network / auth APIs
data/                 synthetic members, policies, providers, authorizations
examples/             five HL7 / X12 inputs + index.json
logs/                 recorded LLM conversation logs for the five examples
scripts/              record_examples.py, e2e-extension.mjs
tests/                26 deterministic tests (no API calls)
```

## Tests

```sh
.venv/bin/python -m pytest -q       # 26 passed
npm install
node node_modules/playwright-core/cli.js install chromium
npm run e2e                          # loads the real extension in Chromium
```

The pytest suite covers both parsers, every tool and its error hints, the
loop's full-transcript behaviour, invalid-JSON recovery, invalid-verdict
recovery, unknown-tool recovery, the max-iteration error, and the API's NDJSON
stream. The e2e test loads the unpacked extension, gets the example list from
the real server, feeds the panel a recorded NDJSON stream, asserts the five
step cards/verdict, and exercises Download JSON and Clear. Screenshots land in
`docs/screenshots/`.

## Demo video

Recording plan and narration: [docs/VIDEO_SCRIPT.md](docs/VIDEO_SCRIPT.md).
Demo video URL: **`<!-- YouTube link -->`**

## Limits (deliberate)

This is a working prototype, not a clinical system. HL7 parsing covers the fields the
prototype needs (ADT with a PR1 procedure) rather than every HL7 message; X12
parsing accepts 278 requests only; the payer is a local mock; there is no
submission, authentication, audit log or persistence. Every identifier the
agent passes to a lookup must come from `parse_message`; the prompt and tool
hints both enforce that.

PreAuth Pilot is also the first agent surface for OpenInterLinkX: tool
descriptions/JSON Schemas, deterministic validation, readable error hints and
a complete agent trace — the same contract a module registry will need.

The X12 278 fixture is adapted from an MIT-licensed sample; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
