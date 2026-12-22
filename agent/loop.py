"""The PreAuth Pilot agent loop.

This follows the Session 3 pattern: every LLM call sees the entire transcript
so far (system prompt, user message, every assistant reply and every tool
result), the reply is parsed as JSON, and a tool call is executed before the
next LLM call. The loop ends when the model returns a verdict.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import date, datetime, timezone
from typing import Any, Callable, Iterator

from .llm import call_llm, model_name
from .prompts import VERDICTS, build_system_prompt, build_user_message
from .tools import call_tool

DEFAULT_MAX_ITERATIONS = 12


def parse_json_reply(text: str) -> dict[str, Any]:
    """Parse one assistant reply, tolerating markdown fences around the JSON."""
    s = (text or "").strip()
    if s.startswith("```"):
        lines = s.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    try:
        obj = json.loads(s)
    except json.JSONDecodeError:
        start, end = s.find("{"), s.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("the reply did not contain a JSON object")
        try:
            obj = json.loads(s[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ValueError(f"the reply was not valid JSON: {exc.msg}") from exc
    if not isinstance(obj, dict):
        raise ValueError("the reply must be one JSON object, not a list or scalar")
    return obj


def render_prompt(messages: list[dict[str, str]]) -> str:
    """Turn the whole message history into the prompt for the next LLM call.

    Mirrors the Session 3 helper: the next query contains every earlier user
    message, assistant reply and tool result - no summarising, no trimming.
    """
    chunks: list[str] = []
    for message in messages:
        role, content = message["role"], message["content"]
        if role == "system":
            chunks.append(content)
        elif role == "user":
            chunks.append(f"User: {content}")
        elif role == "assistant":
            chunks.append(f"Assistant: {content}")
        elif role == "tool":
            chunks.append(f"Tool Result: {content}")
    return "\n\n".join(chunks)


def run_agent_events(
    user_message: str,
    *,
    llm: Callable[[str], str] | None = None,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
    today: str | None = None,
    model: str | None = None,
) -> Iterator[dict[str, Any]]:
    """Run the loop, yielding progress events as they happen.

    Events: start -> (step | note)* -> final | error. The final/error event
    carries the full run record.
    """
    llm = llm or call_llm
    today = today or date.today().isoformat()
    model = model or model_name()
    run_id = uuid.uuid4().hex[:12]
    started = time.perf_counter()
    created_at = datetime.now(timezone.utc).isoformat()

    messages: list[dict[str, str]] = [
        {"role": "system", "content": build_system_prompt(today, max_iterations)},
        {"role": "user", "content": build_user_message(user_message)},
    ]
    steps: list[dict[str, Any]] = []
    notes: list[str] = []
    llm_calls = 0

    def make_record(**extra: Any) -> dict[str, Any]:
        record = {
            "run_id": run_id,
            "created_at": created_at,
            "model": model,
            "input": user_message,
            "max_iterations": max_iterations,
            "llm_calls": llm_calls,
            "steps": steps,
            "notes": notes,
            "transcript": messages,
            "duration_ms": round((time.perf_counter() - started) * 1000),
        }
        record.update(extra)
        return record

    yield {
        "type": "start",
        "run_id": run_id,
        "model": model,
        "max_iterations": max_iterations,
    }

    for _ in range(max_iterations):
        llm_calls += 1
        prompt = render_prompt(messages)
        call_started = time.perf_counter()
        try:
            raw = llm(prompt)
        except Exception as exc:  # network, auth, quota, ...
            error = f"LLM call failed: {type(exc).__name__}: {exc}"
            yield {"type": "error", "error": error, "record": make_record(error=error)}
            return
        llm_ms = round((time.perf_counter() - call_started) * 1000)

        try:
            parsed = parse_json_reply(raw)
        except ValueError as exc:
            messages.append({"role": "assistant", "content": raw})
            messages.append(
                {
                    "role": "user",
                    "content": "Your previous reply was not a valid JSON object. Reply with ONE JSON object only, following the RESPONSE FORMAT exactly.",
                }
            )
            notes.append(f"Model reply was not valid JSON ({exc}); asked it to try again.")
            yield {"type": "note", "text": f"Model reply was not valid JSON ({exc}); asked it to try again."}
            continue

        # ---- a tool call ------------------------------------------------
        if parsed.get("tool_name"):
            name = str(parsed.get("tool_name"))
            args = parsed.get("tool_arguments")
            if args is None:
                args = {}
            thought = str(parsed.get("thought", "") or "")
            tool_started = time.perf_counter()
            result = call_tool(name, args)
            tool_ms = round((time.perf_counter() - tool_started) * 1000)
            step_index = len(steps) + 1
            step = {
                "index": step_index,
                "thought": thought,
                "tool_name": name,
                "tool_arguments": args,
                "tool_result": result,
                "llm_raw": raw,
                "llm_ms": llm_ms,
                "tool_ms": tool_ms,
            }
            steps.append(step)
            messages.append({"role": "assistant", "content": raw})
            messages.append({"role": "tool", "content": json.dumps(result, ensure_ascii=False)})
            yield {"type": "step", **step}
            continue

        # ---- a final answer ---------------------------------------------
        if "answer" in parsed or "verdict" in parsed:
            answer = parsed.get("answer")
            verdict = str(parsed.get("verdict", "")).strip().upper()
            if not isinstance(answer, str) or not answer.strip() or verdict not in VERDICTS:
                messages.append({"role": "assistant", "content": raw})
                messages.append(
                    {
                        "role": "user",
                        "content": "Your final reply needs a non-empty 'answer' string and a 'verdict' that is exactly one of: "
                        + ", ".join(VERDICTS)
                        + ". Reply with the corrected final JSON object.",
                    }
                )
                note = "Final reply was missing a valid verdict or answer; asked it to correct the JSON."
                notes.append(note)
                yield {"type": "note", "text": note}
                continue

            messages.append({"role": "assistant", "content": raw})
            record = make_record(
                verdict=verdict,
                answer=answer.strip(),
                final_thought=str(parsed.get("thought", "") or ""),
                error=None,
            )
            yield {
                "type": "final",
                "verdict": verdict,
                "answer": record["answer"],
                "thought": record["final_thought"],
                "record": record,
            }
            return

        # ---- JSON that is neither a tool call nor a final answer --------
        messages.append({"role": "assistant", "content": raw})
        messages.append(
            {
                "role": "user",
                "content": "Your JSON did not have a tool_name or an answer. Reply with either "
                '{"thought": "...", "tool_name": "...", "tool_arguments": {...}} or '
                '{"thought": "...", "verdict": "...", "answer": "..."}.',
            }
        )
        note = "Model reply was JSON but neither a tool call nor a final answer; asked it to try again."
        notes.append(note)
        yield {"type": "note", "text": note}

    error = f"Agent did not finish within {max_iterations} LLM calls."
    yield {"type": "error", "error": error, "record": make_record(error=error)}


def run_agent(
    user_message: str,
    *,
    llm: Callable[[str], str] | None = None,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
    today: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Run the loop to completion and return its record."""
    record: dict[str, Any] | None = None
    for event in run_agent_events(
        user_message,
        llm=llm,
        max_iterations=max_iterations,
        today=today,
        model=model,
    ):
        if event["type"] in ("final", "error"):
            record = event["record"]
    if record is None:  # pragma: no cover - defensive
        raise RuntimeError("The agent loop produced neither a final answer nor an error.")
    return record
