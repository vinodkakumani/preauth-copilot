# PreAuth Pilot demo video — 2:42

**Files:** [preauth-pilot-demo.mp4](demo/preauth-pilot-demo.mp4) · [thumbnail](demo/preauth-pilot-demo-thumbnail.png) · [YouTube](https://youtu.be/U5tinfvR7lM)

1920×1080, 30 fps, H.264 with AAC narration. The Chrome side panel is the real
unpacked extension in Chromium. The tool steps are the live runs in
`logs/runs/`, replayed over a local endpoint in the same shape as
`/api/check/stream`; no API calls are made while recording.

## Timeline

| Starts | Scene | On screen |
|---|---|---|
| 0:00 | Title | Prior-auth eligibility checks that show their work. |
| 0:15 | The pre-submission check | Four payer questions: coverage, prior-auth policy, network, existing authorization. |
| 0:36 | HL7 run — live panel | "A message you already have" → click **Check eligibility**. |
| 0:42 | Step 1 · `parse_message` | Member MEM558273, CPT 73721, 2027-01-15 from the HL7 fields. |
| 0:58 | Step 2 · `check_eligibility` | Coverage is active. |
| 1:03 | Step 3 · `get_prior_auth_policy` | Prior authorization required: criteria, documents, 3-day turnaround. |
| 1:11 | Step 4 · `check_provider_network` | In network, Tier 1. |
| 1:16 | Step 5 · `find_existing_authorization` | An authorization exists — expired. |
| 1:21 | Verdict | `READY_TO_SUBMIT` and what to submit. |
| 1:32 | Export | Copy the log / download the JSON — the whole transcript. |
| 1:43 | X12 278 | Two service lines → two active authorizations → `ALREADY_AUTHORIZED`. |
| 2:01 | Error path | Unknown member → tool error + hint → `NEEDS_REVIEW`. |
| 2:14 | How it works | Chrome side panel → FastAPI → Gemini → five tools. |
| 2:34 | End | PreAuth Pilot · github.com/vinodkakumani/preauth-copilot |

## Narration

The voice is Kokoro-82M (`af_heart`, speed 1.05) via `scripts/demo-video/narrate.py`.
The full line list is in [demo/preauth-pilot-narration.json](demo/preauth-pilot-narration.json).

Re-record with:

```sh
node scripts/demo-video/record.mjs --lines /tmp/preauth-lines.json
.venv/bin/python scripts/demo-video/narrate.py /tmp/preauth-lines.json /tmp/preauth-voice \
    --model /tmp/kokoro-v1.0.onnx --voices /tmp/voices-v1.0.bin
node scripts/demo-video/record.mjs --voice /tmp/preauth-voice
```

The recorder writes `docs/demo/preauth-pilot-demo.mp4` and its thumbnail. See
[scripts/demo-video/README.md](../scripts/demo-video/README.md) for prerequisites.
