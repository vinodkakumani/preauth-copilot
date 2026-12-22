from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

import agent.loop as loop
import server


RAW = (Path(__file__).resolve().parent.parent / "examples" / "01-hl7-ready-to-submit.hl7").read_text()


def _fake_llm(monkeypatch):
    replies = iter(
        [
            json.dumps(
                {
                    "thought": "Parse the message first.",
                    "tool_name": "parse_message",
                    "tool_arguments": {"raw_message": RAW},
                }
            ),
            json.dumps({"thought": "Done.", "verdict": "READY_TO_SUBMIT", "answer": "Eligible."}),
        ]
    )
    monkeypatch.setattr(loop, "call_llm", lambda prompt: next(replies))


def test_health_and_examples(live_server):
    client = TestClient(server.app)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["service"] == "preauth-pilot"

    examples = client.get("/api/examples")
    assert examples.status_code == 200
    assert len(examples.json()) == 5
    assert examples.json()[0]["text"].startswith("MSH")


def test_check_endpoint_returns_a_full_record(live_server, monkeypatch):
    _fake_llm(monkeypatch)
    client = TestClient(server.app)
    res = client.post("/api/check", json={"message": RAW, "max_iterations": 4})
    assert res.status_code == 200
    record = res.json()
    assert record["verdict"] == "READY_TO_SUBMIT"
    assert record["steps"][0]["tool_name"] == "parse_message"
    assert record["transcript"][0]["role"] == "system"
    assert "input" in record


def test_stream_endpoint_emits_ndjson_events(live_server, monkeypatch):
    _fake_llm(monkeypatch)
    client = TestClient(server.app)
    with client.stream("POST", "/api/check/stream", json={"message": RAW, "max_iterations": 4}) as res:
        assert res.status_code == 200
        events = [json.loads(line) for line in res.iter_lines() if line.strip()]
    types = [e["type"] for e in events]
    assert types[0] == "start"
    assert "step" in types
    assert types[-1] == "final"
    assert events[-1]["record"]["verdict"] == "READY_TO_SUBMIT"


def test_blank_message_is_rejected(live_server):
    client = TestClient(server.app)
    assert client.post("/api/check", json={"message": "   "}).status_code == 400
