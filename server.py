"""PreAuth Pilot - FastAPI server: the agent API and the simulated payer API.

Run:
    .venv/bin/python server.py

Endpoints:
    GET  /health
    GET  /api/examples
    POST /api/check          -> complete run record (JSON)
    POST /api/check/stream   -> newline-delimited JSON events while the agent runs
    /mock-api/...            -> the simulated payer APIs (see docs at /docs)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

# The tool functions call this server's own /mock-api endpoints over HTTP.
# Default to the port used by the README quick start.
os.environ.setdefault("PREAUTH_API_BASE", f"http://127.0.0.1:{os.environ.get('PREAUTH_PORT', '8000')}")

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from agent.llm import model_name  # noqa: E402
from agent.loop import DEFAULT_MAX_ITERATIONS, run_agent, run_agent_events  # noqa: E402
from mock_api.router import router as mock_api_router  # noqa: E402

app = FastAPI(
    title="PreAuth Pilot",
    version="0.1.0",
    description="A small agentic prior-authorization eligibility demo: HL7 v2 / X12 278 in, tool-backed verdict out.",
)
app.include_router(mock_api_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class CheckRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=20_000, description="Raw HL7 v2 or X12 278 message text.")
    max_iterations: int = Field(DEFAULT_MAX_ITERATIONS, ge=1, le=20)


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "preauth-pilot",
        "model": model_name(),
        "llm_configured": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
    }


@app.get("/api/examples")
def examples() -> list[dict[str, Any]]:
    index = json.loads((ROOT / "examples" / "index.json").read_text(encoding="utf-8"))
    for item in index:
        item["text"] = (ROOT / "examples" / item["file"]).read_text(encoding="utf-8")
    return index


@app.post("/api/check")
def check(request: CheckRequest) -> dict[str, Any]:
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="message must not be empty")
    return run_agent(request.message, max_iterations=request.max_iterations)


@app.post("/api/check/stream")
def check_stream(request: CheckRequest) -> StreamingResponse:
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="message must not be empty")

    def ndjson():
        try:
            for event in run_agent_events(request.message, max_iterations=request.max_iterations):
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except Exception as exc:  # last-resort: keep the stream parseable for the UI
            yield json.dumps(
                {"type": "error", "error": f"Server error: {type(exc).__name__}: {exc}", "record": None}
            ) + "\n"

    return StreamingResponse(
        ndjson(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PREAUTH_PORT", "8000"))
    os.environ["PREAUTH_API_BASE"] = f"http://127.0.0.1:{port}"
    uvicorn.run(app, host="127.0.0.1", port=port)
