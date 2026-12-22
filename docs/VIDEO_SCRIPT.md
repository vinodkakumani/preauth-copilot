# PreAuth Pilot — demo video plan (3.5–4 minutes)

Goal: show **the loop and the tool trace**, not just the final answer.
Record your Chrome window at 100% while the side panel is open. No terminal
needed unless you want a 5-second "the mock payer API is Python" shot.

## Before you hit record

- `.venv/bin/python server.py` is running; `http://127.0.0.1:8000/health` says
  `server online`.
- The unpacked `extension/` is loaded (`chrome://extensions` → Load unpacked).
- The panel is showing the first example (`HL7 · MRI knee — ready to submit`).

## Shot list / narration

| Time | What you show | What you say |
|---|---|---|
| 0:00–0:20 | Panel, title, example selected | "This is PreAuth Pilot. You paste an HL7 v2 or X12 278 message and an agent checks whether the patient is eligible for a prior-auth request. The LLM cannot know eligibility by itself — coverage lives in a payer API." |
| 0:20–0:40 | Show the raw HL7 message and click **Check eligibility**; spinner starts | "The model gets the message and five tools. It must parse the message first, then decide what to check. Every LLM call carries the whole conversation so far." |
| 0:40–1:25 | First trace card `parse_message`: thought, CALL arguments, RESULT member/service; expand JSON | "This is the agent's stated thought, the exact arguments, and the parser result. The raw LLM reply is JSON: thought + tool name + arguments. The next call includes this result in full." |
| 1:25–2:05 | Cards `check_eligibility`, `get_prior_auth_policy`, `check_provider_network`, `find_existing_authorization` (scroll as they stream in) | "Coverage is ACTIVE. The policy says CPT 73721 needs prior auth and lists the criteria and documents. The provider is in-network. The existing authorization tool finds an expired record, not an active one." |
| 2:05–2:35 | Verdict card `READY_TO_SUBMIT`; point at "6 LLM calls · 5 tool calls"; show answer text | "Only after those five evidence calls does it give a verdict. The answer quotes the member, plan, network status, documentation and turnaround. Every tool call and result is on screen — not only the final answer." |
| 2:35–2:55 | Expand one result's JSON, click **Download JSON**, show the saved file briefly (optional: **Copy log**) | "You can export the full transcript: the system prompt, every LLM reply, tool arguments and results." |
| 2:55–3:25 | Change the example to **X12 278 · lumbar MRIs — already authorized**, click Check eligibility, scroll to the two `get_prior_auth_policy` calls and both `find_existing_authorization` calls; end on `ALREADY_AUTHORIZED` with two auth numbers | "An X12 278 has two service lines. The agent loops over both codes and quotes both authorization numbers. That is a multi-step loop over real tool results, not a one-shot answer." |
| 3:25–3:45 | Change to **HL7 · unknown member — error path** and run. Show the error card from `check_eligibility` with its hint, then `NEEDS_REVIEW` | "When the member is not found, the tool returns a helpful error and the hint. The agent doesn't invent eligibility and doesn't substitute another member — it ends NEEDS_REVIEW for a human to check." |
| 3:45–4:00 | Quick cut to `agent/tools.py` / `agent/loop.py` (optional) and the `logs/` folder | "The repo has five tools with names, descriptions, schemas, helpful errors, the full loop, 26 passing tests, and the recorded logs for every example." |

## Publishing the demo

Upload the video as Unlisted or Public and add its URL to the README's Demo
video line. Push `preauth-copilot` to GitHub and link the repo beside the video.

## Quick checks before upload

- The YouTube visibility is **Unlisted** or Public, not Private.
- The video shows at least one full tool trace and a final verdict.
- The three example runs you show (happy path, X12 multi-service, error path)
  are the same ones in `logs/`.
- Don't show `.env` or the API key on screen.
