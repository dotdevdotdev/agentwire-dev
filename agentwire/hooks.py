"""``agentwire hook``: what Claude Code runs when a session idles or asks permission.

It speaks an alert, and offers the permission prompt in the portal. It never
decides by itself: with no answer from a person it prints nothing, and Claude
Code's own prompt stays in charge.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import traceback

from . import client, paths, tmux
from . import config as config_module
from .config import Config
from .permission_summary import spoken_name, summarize

#: These need an answer, not a yes or no, so they are only announced.
_NOT_APPROVABLE = {"AskUserQuestion", "ExitPlanMode"}


def _session() -> str | None:
    pane = os.environ.get("TMUX_PANE")
    if not pane:
        return None
    return tmux.run("display-message", "-p", "-t", pane, "#{session_name}", check=False).strip() or None


def _speak(text: str) -> None:
    """Say it in a process of its own, so Claude never waits for the sound."""
    subprocess.Popen(
        [paths.cli(), "say", "--", text],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _on_permission(config: Config, session: str, payload: dict) -> dict | None:
    if not config.alerts.permission:
        return None
    tool = str(payload.get("tool_name") or "")
    text = summarize(session, payload)
    if config.tts.enabled:
        _speak(text)
    wait = 0 if tool in _NOT_APPROVABLE else config.alerts.permission_wait
    tool_input = payload.get("tool_input")
    response = client.post(config, "/api/permissions", {
        "session": session, "text": text, "tool": tool, "wait": wait,
        "input": tool_input if isinstance(tool_input, dict) else {},
    }, timeout=wait + 10)
    if response is None:
        return None
    behavior = response.json().get("behavior")
    if behavior not in ("allow", "deny"):
        return None
    decision = {"behavior": behavior}
    if behavior == "deny":
        decision["message"] = "The user denied this in the AgentWire portal."
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}}


def handle(payload: dict) -> dict | None:
    """The JSON to answer Claude Code with, or None to stay out of the way."""
    session = _session()
    if not session:
        return None
    config = config_module.load()
    event = payload.get("hook_event_name")
    if event == "PermissionRequest":
        return _on_permission(config, session, payload)
    if event == "Notification" and payload.get("notification_type") == "idle_prompt":
        if config.alerts.idle and config.tts.enabled:
            _speak(f"{spoken_name(session)} is waiting for you.")
    return None


def main() -> int:
    """Always exits 0: a broken alert must never get in Claude's way."""
    try:
        reply = handle(json.load(sys.stdin))
        if reply:
            print(json.dumps(reply))
    except Exception:
        try:
            log = paths.home() / "logs" / "hook.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a") as f:
                traceback.print_exc(file=f)
        except OSError:
            pass
    return 0
