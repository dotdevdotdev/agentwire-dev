import io
import json

import pytest

from agentwire import hooks


class Answer:
    def __init__(self, behavior):
        self.behavior = behavior

    def json(self):
        return {"behavior": self.behavior}


@pytest.fixture
def world(monkeypatch):
    """In tmux session ``demo``; records speech and what the portal is asked."""
    state = {"spoken": [], "asked": [], "answer": None}

    def post(config, path, body, timeout):
        state["asked"].append((path, body, timeout))
        return state["answer"]

    monkeypatch.setattr(hooks.tmux, "current_session", lambda: "demo")
    monkeypatch.setattr(hooks, "_speak", state["spoken"].append)
    monkeypatch.setattr(hooks.client, "post", post)
    return state


def run(monkeypatch, capsys, payload) -> dict | None:
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    assert hooks.main() == 0
    out = capsys.readouterr().out
    return json.loads(out) if out else None


BASH = {"hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "ls"}}


def test_a_click_becomes_the_reply_claude_accepts(world, monkeypatch, capsys):
    world["answer"] = Answer("allow")
    assert run(monkeypatch, capsys, BASH) == {"hookSpecificOutput": {
        "hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}
    world["answer"] = Answer("deny")
    decision = run(monkeypatch, capsys, BASH)["hookSpecificOutput"]["decision"]
    assert decision["behavior"] == "deny" and decision["message"]
    assert len(world["spoken"]) == 2 and "demo" in world["spoken"][0]


def test_without_a_click_claude_asks_as_usual(world, monkeypatch, capsys):
    for answer in (None, Answer(None), Answer("garbage")):  # portal down, timed out, broken
        world["answer"] = answer
        assert run(monkeypatch, capsys, BASH) is None
    assert max(timeout for _, _, timeout in world["asked"]) <= 60


def test_a_question_is_announced_but_not_approvable(world, monkeypatch, capsys):
    run(monkeypatch, capsys, {**BASH, "tool_name": "AskUserQuestion"})
    assert world["asked"][0][1]["wait"] == 0 and world["spoken"]


def test_idle_is_spoken(world, monkeypatch, capsys, configure):
    idle = {"hook_event_name": "Notification", "notification_type": "idle_prompt"}
    run(monkeypatch, capsys, idle)
    assert world["spoken"] == ["demo is waiting for you."]
    run(monkeypatch, capsys, {**idle, "notification_type": "auth_success"})
    configure("alerts: {idle: false}")
    run(monkeypatch, capsys, idle)
    configure("tts: {enabled: false}")
    run(monkeypatch, capsys, idle)
    run(monkeypatch, capsys, BASH)
    assert len(world["spoken"]) == 1


def test_a_broken_hook_stays_out_of_the_way(world, monkeypatch, capsys, configure, isolated):
    configure("alerts: [")
    assert run(monkeypatch, capsys, BASH) is None
    assert "Traceback" in (isolated / ".agentwire/logs/hook.log").read_text()


def test_sessions_outside_tmux_are_left_alone(monkeypatch, capsys):
    monkeypatch.setattr(hooks, "_speak", lambda text: pytest.fail("spoke"))
    assert run(monkeypatch, capsys, BASH) is None
