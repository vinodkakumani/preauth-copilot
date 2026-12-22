from __future__ import annotations

import json
from pathlib import Path

from agent.loop import parse_json_reply, render_prompt, run_agent, run_agent_events


RAW = (Path(__file__).resolve().parent.parent / "examples" / "01-hl7-ready-to-submit.hl7").read_text()


class FakeLLM:
    """Scripted LLM: returns the given replies in order and records every prompt."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self.replies:
            raise AssertionError("FakeLLM ran out of replies")
        return self.replies.pop(0)


def parse_call() -> str:
    return json.dumps(
        {
            "thought": "Parse the message first.",
            "tool_name": "parse_message",
            "tool_arguments": {"raw_message": RAW},
        }
    )


def final(verdict: str = "READY_TO_SUBMIT") -> str:
    return json.dumps({"thought": "Enough evidence.", "verdict": verdict, "answer": "The patient is eligible."})


def test_parse_json_reply_handles_code_fences():
    assert parse_json_reply('```json\n{"answer":"x"}\n```') == {"answer": "x"}
    assert parse_json_reply('some preamble {"a": 1} trailing') == {"a": 1}


def test_render_prompt_includes_all_roles():
    prompt = render_prompt(
        [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": "U1"},
            {"role": "assistant", "content": "A1"},
            {"role": "tool", "content": "T1"},
        ]
    )
    assert "SYS" in prompt and "User: U1" in prompt and "Assistant: A1" in prompt and "Tool Result: T1" in prompt


def test_loop_executes_a_tool_and_the_next_query_carries_the_whole_history(live_server):
    llm = FakeLLM([parse_call(), final()])
    events = list(run_agent_events(RAW, llm=llm, max_iterations=5, today="2026-12-22", model="test-model"))

    assert events[0]["type"] == "start"
    assert events[-1]["type"] == "final"
    record = events[-1]["record"]
    assert record["verdict"] == "READY_TO_SUBMIT"
    assert record["llm_calls"] == 2
    assert record["steps"][0]["tool_name"] == "parse_message"
    assert record["steps"][0]["tool_result"]["ok"] is True
    assert record["steps"][0]["tool_result"]["data"]["member_id"] == "MEM558273"

    # Query 2 was rendered from the full history: system + user + assistant reply + tool result.
    second = llm.prompts[1]
    assert "PreAuth Pilot" in second
    assert RAW in second
    assert '"tool_name": "parse_message"' in second
    assert "Tool Result:" in second
    assert "MEM558273" in second
    assert len(record["transcript"]) == 5  # system, user, assistant tool call, tool result, assistant final


def test_invalid_json_reply_gets_a_retry_note(live_server):
    llm = FakeLLM(["not json at all", parse_call(), final()])
    events = list(run_agent_events(RAW, llm=llm, max_iterations=5, today="2026-12-22", model="test-model"))
    notes = [e for e in events if e["type"] == "note"]
    assert len(notes) == 1
    record = events[-1]["record"]
    assert record["verdict"] == "READY_TO_SUBMIT"
    assert record["llm_calls"] == 3
    # The invalid reply and the correction request remain in the transcript.
    assert any("not a valid JSON object" in m["content"] for m in record["transcript"] if m["role"] == "user")


def test_invalid_verdict_is_rejected_and_corrected(live_server):
    llm = FakeLLM([parse_call(), json.dumps({"verdict": "MAYBE", "answer": "hmm"}), final()])
    events = list(run_agent_events(RAW, llm=llm, max_iterations=5, today="2026-12-22", model="test-model"))
    assert any(e["type"] == "note" for e in events)
    assert events[-1]["type"] == "final"
    assert events[-1]["record"]["verdict"] == "READY_TO_SUBMIT"


def test_unknown_tool_result_is_fed_back_and_the_model_can_recover(live_server):
    llm = FakeLLM(
        [
            json.dumps({"thought": "Try something", "tool_name": "nope", "tool_arguments": {}}),
            parse_call(),
            final(),
        ]
    )
    record = run_agent(RAW, llm=llm, max_iterations=5, today="2026-12-22", model="test-model")
    assert record["steps"][0]["tool_result"]["ok"] is False
    assert "Available tools" in record["steps"][0]["tool_result"]["hint"]
    assert "Unknown tool" in llm.prompts[1]
    assert record["verdict"] == "READY_TO_SUBMIT"


def test_max_iterations_returns_an_error_record(live_server):
    llm = FakeLLM([parse_call()] * 2)
    events = list(run_agent_events(RAW, llm=llm, max_iterations=2, today="2026-12-22", model="test-model"))
    assert events[-1]["type"] == "error"
    record = events[-1]["record"]
    assert "did not finish" in record["error"]
    assert record["llm_calls"] == 2
