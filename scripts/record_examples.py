#!/usr/bin/env python3
"""Record live Gemini runs for the examples and write the submission logs.

Usage (with the server running on http://127.0.0.1:8000):
    .venv/bin/python scripts/record_examples.py
    .venv/bin/python scripts/record_examples.py --only hl7-ready

Writes:
    logs/runs/<id>.json  - the complete run record (transcript, steps, timings)
    logs/<id>.md         - a readable conversation/tool-call log to paste into a repo
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
LOGS = ROOT / "logs"
RUNS = LOGS / "runs"


def load_index() -> list[dict]:
    return json.loads((EXAMPLES / "index.json").read_text(encoding="utf-8"))


def tool_counts(record: dict) -> str:
    counts: dict[str, int] = {}
    for step in record.get("steps", []):
        counts[step["tool_name"]] = counts.get(step["tool_name"], 0) + 1
    return ", ".join(f"`{name}`" + (f" x{n}" if n > 1 else "") for name, n in counts.items()) or "(none)"


def pretty(value) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False)


def render_markdown(meta: dict, record: dict) -> str:
    verdict = record.get("verdict") or "ERROR"
    lines: list[str] = [
        f"# {meta['label']}",
        "",
        f"**Verdict:** `{verdict}`  ",
        f"**Example file:** `examples/{meta['file']}`  ",
        f"**Model:** `{record.get('model')}`  ",
        f"**LLM calls:** {record.get('llm_calls')} · **Tool calls:** {len(record.get('steps', []))} · "
        f"**Duration:** {record.get('duration_ms', 0) / 1000:.1f} s  ",
        f"**Run id:** `{record.get('run_id')}` · **Created:** {record.get('created_at')}",
        "",
        "## Tools used",
        "",
        tool_counts(record),
        "",
        "## Conversation",
        "",
        "### 1. System prompt (sent with every LLM call)",
        "",
        "```text",
        record["transcript"][0]["content"].rstrip(),
        "```",
        "",
        "### 2. User message",
        "",
        "```text",
        record["transcript"][1]["content"].rstrip(),
        "```",
        "",
        "### 3. Agent loop",
        "",
        "Each turn below is one LLM call. Its full prompt was the system prompt plus every message above and every earlier assistant/tool turn - the history is never summarised or trimmed.",
        "",
    ]

    if record.get("notes"):
        lines += ["**Recovery notes (still part of the transcript):**", ""]
        lines += [f"- {note}" for note in record["notes"]]
        lines += [""]

    for step in record.get("steps", []):
        lines += [
            f"#### Step {step['index']} - call `{step['tool_name']}`",
            "",
            f"**Thought (from the model):** {step.get('thought', '')}",
            "",
            "**Tool arguments**",
            "",
            "```json",
            pretty(step["tool_arguments"]),
            "```",
            "",
        ]
        if step.get("tool_result", {}).get("ok") is True:
            result = step["tool_result"].get("data")
            lines += ["**Tool result**", "", "```json", pretty(result), "```", ""]
        else:
            lines += ["**Tool error (fed back to the model)**", "", "```json", pretty(step["tool_result"]), "```", ""]
        lines += [
            f"**Raw LLM reply** (finishes with the tool call above)",
            "",
            "```json",
            step["llm_raw"].strip(),
            "```",
            "",
        ]

    lines += [
        "### 4. Final LLM reply",
        "",
        f"**Thought:** {record.get('final_thought', '')}",
        "",
        f"**Verdict:** `{verdict}`",
        "",
        "```json",
        record["transcript"][-1]["content"].strip(),
        "```",
        "",
        "### 5. Answer shown to the user",
        "",
        record.get("answer", record.get("error", "")),
        "",
        f"[Full structured run record](runs/{meta['id']}.json) - includes the complete transcript, timings and arguments.",
        "",
    ]
    if record.get("error"):
        lines += [f"**Error:** {record['error']}", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--only", action="append", help="example id (can repeat)")
    parser.add_argument("--max-iterations", type=int, default=12)
    parser.add_argument("--pause", type=float, default=20, help="seconds to wait between examples (free-tier RPM headroom)")
    args = parser.parse_args()

    RUNS.mkdir(parents=True, exist_ok=True)
    index = load_index()
    chosen = [m for m in index if not args.only or m["id"] in args.only]
    failures = 0
    for i, meta in enumerate(chosen, 1):
        text = (EXAMPLES / meta["file"]).read_text(encoding="utf-8")
        print(f"[{i}/{len(chosen)}] {meta['id']} ...", flush=True)
        started = time.time()
        response = requests.post(
            args.base.rstrip("/") + "/api/check",
            json={"message": text, "max_iterations": args.max_iterations},
            timeout=600,
        )
        response.raise_for_status()
        record = response.json()
        (RUNS / f"{meta['id']}.json").write_text(pretty(record) + "\n", encoding="utf-8")
        (LOGS / f"{meta['id']}.md").write_text(render_markdown(meta, record), encoding="utf-8")
        elapsed = time.time() - started
        ok = record.get("verdict") is not None
        failures += 0 if ok else 1
        print(
            f"    -> {record.get('verdict') or 'ERROR'} | {record.get('llm_calls')} LLM calls | "
            f"{len(record.get('steps', []))} tools | {elapsed:.0f}s",
            flush=True,
        )
        if not ok:
            print("    ->", record.get("error"), flush=True)
        if i < len(chosen) and args.pause:
            time.sleep(args.pause)
    print(f"done: {len(chosen) - failures}/{len(chosen)} finished with a verdict")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
