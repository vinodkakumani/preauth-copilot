"""Gemini transport for PreAuth Pilot.

The class example used google-genai in a plain loop; this is the same call,
with JSON output mode turned on so a reply is a single JSON object.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DEFAULT_MODEL = "gemini-3.1-flash-lite"


def model_name() -> str:
    return (os.environ.get("PREAUTH_MODEL") or os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL).strip()


def call_llm(prompt: str) -> str:
    """Send one prompt to Gemini and return the raw text reply."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Copy .env.example to .env and add a key from "
            "https://aistudio.google.com/apikey"
        )

    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=api_key,
        # Never let a hung HTTP request stall the agent loop forever.
        http_options=types.HttpOptions(timeout=60000),
    )
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.0,
        max_output_tokens=2048,
        # A small thinking budget: with the default the model spent ~1,900
        # thought tokens and ran into max_output_tokens mid-answer.
        thinking_config=types.ThinkingConfig(thinking_budget=256),
    )
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            response = client.models.generate_content(
                model=model_name(),
                contents=prompt,
                config=config,
            )
            text = response.text or ""
            if not text.strip():
                raise RuntimeError("Gemini returned an empty response.")
            return text
        except Exception as exc:  # retry short rate-limit / transient errors
            last_error = exc
            status = getattr(exc, "code", None)
            if attempt == 3 or status not in (None, 429, 500, 502, 503, 504):
                break
            # Free-tier 429s tell us how long to wait. Respect that instead of
            # hammering the API with a short exponential backoff.
            match = re.search(r"retry in ([0-9.]+)s", str(exc)) or re.search(
                r"retryDelay'?:?\s*['\"]?([0-9]+)s", str(exc)
            )
            delay = min(float(match.group(1)) + 2, 90) if match else 2 * (attempt + 1)
            time.sleep(delay)
    raise last_error  # type: ignore[misc]
