# PreAuth Pilot

**The eligibility check before the prior-authorization request goes out.**

PreAuth Pilot is a Chrome side-panel agent for clinic teams. Paste the HL7 v2
or X12 278 message you already have. It checks the payer's rules for that
patient and service, then tells you whether the prior-authorization request
is ready to submit — showing every thought, tool call and result.

## What is prior authorization?

In US healthcare, prior authorization (also called **pre-certification**) is a
health insurer's requirement that a service be approved before it is delivered.
The plan — the *payer* — checks that the service is covered for this member
and meets its rules. Common examples are MRIs, surgeries, specialty drugs and
out-of-network referrals.

Without that approval a claim can be denied; a late or incomplete request can
delay the scan or the procedure. It is an administrative approval process,
separate from the clinical decision to treat.

**"Eligibility" in this project means one specific thing: is this
prior-authorization request ready?** That is:

- the member's coverage is active on the date of service;
- the payer covers the service, and its policy says whether prior authorization
  is required;
- the ordering provider is in the payer's network;
- and no authorization is already active on file.

It does **not** predict whether the payer will approve the clinical request.
An LLM can read the message, but it cannot know these answers — they live in
payer APIs. That is why the agent calls tools.

*Terms: payer = the health plan or insurer; member = the patient on that plan;
CPT code = the procedure/service code; HL7 v2 = the message format EHRs use;
X12 278 = the standard prior-authorization request transaction.*

## The problem

Before a coordinator can submit a prior-authorization request, they have to
answer a short but repetitive set of questions in different places: the EHR,
the payer portal, the network directory, a policy PDF, or a phone call.

- Is coverage active on the service date?
- Does this payer require prior authorization for this code — and what
  clinical criteria and documents does it want?
- Is the ordering provider in network?
- Is there already an active authorization, or did the old one expire?

Every missing detail is another call, another rework or another rejected
request — while the patient waits. A bare LLM would guess those facts.
PreAuth Pilot automates the pre-submission check from the message the clinic
already has.

## How it helps

- **One check, not four lookups.** One run checks coverage, policy, network
  and existing authorizations together.
- **Catch the problem before submitting.** It surfaces whether prior auth is
  needed, which documents and criteria apply, and whether the provider is in
  network.
- **An audit trail, not a black box.** Every verdict comes with the exact tool
  call, arguments and payer response behind it — the expiry message is
  visible, the authorization number is quoted.
- **No re-keying.** It reads the HL7 or X12 message; staff do not retype the
  patient, service code or provider.
- **A clear next step.** Submit the request with this documentation, fix this
  member ID, or do nothing because no prior auth is needed.

The result is less manual rework and fewer avoidable denials on the way to
care.

## Who it is for

Customers are clinics and organisations that send prior-authorization requests:

- **Specialty practices and imaging centers** (orthopedics, radiology,
  cardiology, surgery) that order high volumes of scans and procedures.
- **Ambulatory surgery centers and health-system access centers.**
- **Revenue-cycle management (RCM) and billing companies** that run prior-auth
  work for several practices.
- **EHR and integration teams** that want the check where their HL7/X12
  messages already live.

The daily users are **prior-authorization coordinators, referral coordinators
and front-desk staff**. The buyer is typically the **practice manager,
director of revenue cycle or COO**.

This is not a payer medical-review tool, a patient-facing price lookup or a
submission portal. It is the pre-submission check that makes the request
correct before anyone sends it.

## What you get

One run ends in a single verdict:

| Verdict | What it tells the coordinator |
|---|---|
| `READY_TO_SUBMIT` | Coverage active, provider in network, prior auth required, and no active authorization on file — submit the request. |
| `NO_PRIOR_AUTH_NEEDED` | Coverage active, provider in network, and the payer's policy says this service needs no prior authorization. |
| `ALREADY_AUTHORIZED` | An active authorization is on file (its number is in the answer); nothing to send. |
| `NOT_ELIGIBLE` | Coverage is inactive, the member was not found, or the service is not covered. |
| `NEEDS_REVIEW` | Missing data, a tool error, an out-of-network provider or conflicting evidence — a human should check. |

Each run also returns the parsed patient, member and service fields, the
policy's required documents and clinical criteria, and a next step. The panel
shows every tool call and result; **Copy log** and **Download JSON** export
the full transcript.

<img src="docs/screenshots/02-result.png" width="430" alt="PreAuth Pilot side panel: READY_TO_SUBMIT verdict and a five-step agent trace">

## How it works

The LLM does not parse the message and it does not remember payer rules. It
gets one job: from the message and the results of the tools it has called,
choose the next tool call or return a verdict.

`parse_message` is deterministic — it reads the real HL7 field positions or
X12 segments. The other four tools call the payer API (`/mock-api/...` in this
prototype, with synthetic data) over HTTP. The model only sees the JSON its
tools return; it never invents payer data. The loop is small: tool call, result
appended to the transcript, next LLM call.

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

## A run, step by step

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

The rules for these five verdicts and the checklist live in
`agent/prompts.py`.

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

[Full exported trace of a `NO_PRIOR_AUTH_NEEDED` run](logs/full-trace-no-prior-auth-needed.md) —
4 LLM calls, 3 tool calls, every message and tool result.

[Full exported trace of an `ALREADY_AUTHORIZED` run](logs/full-trace-already-authorized.md) —
8 LLM calls, 7 tool calls, both service lines, every message and tool result.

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

▶️ **[Watch the 2:42 demo](docs/demo/preauth-pilot-demo.mp4)** · [thumbnail](docs/demo/preauth-pilot-demo-thumbnail.png)

The recording drives the real Chrome side panel through a full HL7 run, an X12
278 with two service lines, and the unknown-member error path. It replays the
same live records that are in `logs/runs/`. The 1920×1080 / 30 fps video and
narration are reproducible from
[`scripts/demo-video/record.mjs`](scripts/demo-video/record.mjs); the outline is
in [docs/VIDEO_SCRIPT.md](docs/VIDEO_SCRIPT.md).

YouTube: **[Watch the demo on YouTube](https://youtu.be/U5tinfvR7lM)**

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
