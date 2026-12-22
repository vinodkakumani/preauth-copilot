"""Shared fixtures: run the app on a free localhost port for tool tests."""

from __future__ import annotations

import os
import socket
import threading
import time

import pytest
import requests
import uvicorn


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def live_server():
    """Start the FastAPI app in a thread so tools can call the mock payer API over HTTP."""
    from server import app

    port = _free_port()
    previous = os.environ.get("PREAUTH_API_BASE")
    base = f"http://127.0.0.1:{port}"
    os.environ["PREAUTH_API_BASE"] = base
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            if requests.get(base + "/health", timeout=1).status_code == 200:
                break
        except requests.RequestException:
            time.sleep(0.1)
    else:
        raise RuntimeError("test server did not start in time")

    try:
        yield base
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        if previous is None:
            os.environ.pop("PREAUTH_API_BASE", None)
        else:
            os.environ["PREAUTH_API_BASE"] = previous
