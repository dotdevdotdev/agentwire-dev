"""The two background programs agentwire runs: the portal and the voice."""

from __future__ import annotations

import os
import shlex
import time
from pathlib import Path

import requests

from . import paths, tmux
from .errors import AgentwireError


def environment() -> list[str]:
    """tmux flags that carry a non-default ``AGENTWIRE_HOME`` into a new session."""
    override = os.environ.get("AGENTWIRE_HOME")
    return ["-e", f"AGENTWIRE_HOME={override}"] if override else []


def healthy(url: str) -> bool:
    try:
        return requests.get(f"{url}/health", timeout=2).json().get("status") == "ok"
    except (requests.RequestException, ValueError, AttributeError):
        return False


def start(session: str, *args: str, dev: bool = False) -> bool:
    """Run ``agentwire <args>`` in tmux session *session*. False if it already exists."""
    if tmux.exists(session):
        return False
    command = [paths.cli()]
    if dev:
        checkout = Path.cwd()
        if not (checkout / "agentwire" / "__main__.py").is_file():
            raise AgentwireError("--dev runs from source: start it inside the agentwire checkout")
        command = ["uv", "run", "--project", str(checkout), "agentwire"]
    tmux.run("new-session", "-d", "-s", session, "-c", str(Path.home()), *environment(),
             shlex.join([*command, *args]))
    return True


def stop(session: str) -> bool:
    if not tmux.exists(session):
        return False
    tmux.keys(session, "C-c")
    deadline = time.monotonic() + 5
    while tmux.exists(session) and time.monotonic() < deadline:
        time.sleep(0.2)
    tmux.run("kill-session", "-t", f"={session}", check=False)
    return True


def wait_healthy(url: str, timeout: float = 15) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if healthy(url):
            return True
        time.sleep(0.3)
    return False
