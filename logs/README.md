# Example run logs

These are live runs of the agent (`gemini-3.1-flash-lite`) recorded by
`scripts/record_examples.py` through `POST /api/check`.

Each `*.md` file is the readable copy-paste log for one example: the system
prompt, the user message, each model thought, every tool call's arguments and
result, correction notes (if any), and the final verdict + answer. The
matching `runs/*.json` file is the complete structured record including the
whole message transcript and timings.

| Log | Verdict | LLM calls | Tool calls |
|---|---|---|---|
| [hl7-ready.md](hl7-ready.md) | READY_TO_SUBMIT | 6 | 5 |
| [x12-authorized.md](x12-authorized.md) | ALREADY_AUTHORIZED | 8 | 7 |
| [hl7-inactive.md](hl7-inactive.md) | NOT_ELIGIBLE | 3 | 2 |
| [hl7-unknown-member.md](hl7-unknown-member.md) | NEEDS_REVIEW | 3 | 2 |
| [hl7-no-prior-auth.md](hl7-no-prior-auth.md) | NO_PRIOR_AUTH_NEEDED | 5 | 4 |

The system prompt asks for a one-sentence `thought` each turn — a plan, not
hidden chain-of-thought. The transcript also includes the model's raw JSON
replies, so nothing is summarised away.

[Full exported trace of a `NO_PRIOR_AUTH_NEEDED` office-visit run](full-trace-no-prior-auth-needed.md) —
run `a8e5ea93b351`, 4 LLM calls, 3 tool calls, 12.3 seconds.

[Full exported trace of an `ALREADY_AUTHORIZED` X12 278 run](full-trace-already-authorized.md) —
run `7579f364f6c9`, 8 LLM calls, 7 tool calls, 14.9 seconds.
