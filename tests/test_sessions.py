import json
import subprocess

import pytest

from agentwire import paths, sessions, tmux
from agentwire.errors import AgentwireError
from agentwire.sessions import LaunchOptions


def argv(state, name):
    reports = [json.loads(f.read_text()) for f in state.glob("*.json")]
    return next(r["argv"] for r in reports if r["name"] == name)


def heard(name, text):
    return tmux._wait_for(lambda: f"heard: {text}" in sessions.output(name), 5)


def test_a_session_from_start_to_stop(fake_claude, project):
    started = sessions.new("demo", first_message="it's $HOME `day`\none")
    assert started["state"] == "ready" and started["path"] == str(project)
    assert "it's $HOME `day`\none" in argv(fake_claude, "demo")  # nothing expanded

    [row] = sessions.listing()
    assert (row["name"], row["status"], row["path"]) == ("demo", "idle", str(project))
    assert (row["posture"], row["role"], row["service"]) == ("auto", "worker", False)

    sessions.send("demo", "héllo; $(whoami)")
    assert heard("demo", "héllo; $(whoami)")

    sessions.kill("demo")
    assert not tmux.exists("demo")
    assert not list(fake_claude.glob("*.json"))  # Claude left by itself
    assert not list((paths.home() / "launch").iterdir())


def test_a_long_first_message_survives(fake_claude, project):
    """tmux refuses a command line over 16 KB."""
    sessions.new("demo", first_message="x" * 40_000)
    assert argv(fake_claude, "demo")[-1] == "x" * 40_000


def test_wide_tables_wrap_instead_of_running_off_the_edge(fake_claude, project):
    sessions.new("demo")
    [report] = [json.loads(f.read_text()) for f in fake_claude.glob("*.json")]
    assert report["sideways"] == "0"


def test_no_session_skips_permission_checks(fake_claude, project):
    sessions.new("demo", options=LaunchOptions(posture="prompted", role="none", model="haiku"))
    command = argv(fake_claude, "demo")
    assert command == ["--name", "demo", "--permission-mode", "manual", "--model", "haiku"]
    for posture, mode in (("auto", "auto"), ("prompted", "manual")):
        text = " ".join(sessions.claude_command("x", LaunchOptions(posture=posture)))
        assert f"--permission-mode {mode}" in text
        assert not [bad for bad in ("--allowedTools", "dangerously", "bypass") if bad in text]


def test_send_refuses_a_dialog_and_a_draft(fake_claude, project):
    assert sessions.new("demo", first_message="ask")["state"] == "waiting"
    with pytest.raises(AgentwireError, match="nothing was sent"):
        sessions.send("demo", "hello")
    assert sessions.listing()[0]["waiting_for"] == "permission prompt"  # not answered by it

    sessions.send_keys("demo", ["Enter"])
    assert heard("demo", "ask")
    tmux.keys("demo", "-l", "half a thought")
    with pytest.raises(AgentwireError, match="unsent text"):
        sessions.send("demo", "hello")


def test_stopping_does_not_submit_a_draft(fake_claude, project):
    sessions.new("demo")
    tmux.keys("demo", "-l", "delete everything")
    assert tmux._wait_for(lambda: "delete" in sessions.output("demo"), 5)
    sessions.kill("demo")
    assert not tmux.exists("demo")
    assert list(fake_claude.glob("*.json"))  # closed from outside, nothing typed


def test_two_sessions_do_not_share_a_folder_by_accident(fake_claude, project):
    sessions.new("demo")
    with pytest.raises(AgentwireError, match="already exists"):
        sessions.new("demo")
    with pytest.raises(AgentwireError, match="already runs in"):
        sessions.new("other", path=str(project))
    assert sessions.new("other", path=str(project), allow_shared_dir=True)["state"] == "ready"
    assert sessions.new("other", path=str(project), force=True, allow_shared_dir=True)


def test_worktree_names(fake_claude, project):
    sessions.new("demo/fix.it")
    assert tmux.exists("demo/fix_it")
    command = argv(fake_claude, "demo/fix_it")
    assert command[command.index("--worktree") + 1] == "fix_it"
    sessions.kill("demo/fix_it")

    # Claude cannot branch from a chosen base, so agentwire makes that worktree.
    git = ["git", "-C", str(project), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(project)], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "first"], check=True)
    started = sessions.new("demo/feature/a", base="main")
    assert started["path"] == str(project / ".claude/worktrees/feature+a")
    assert "--worktree" not in argv(fake_claude, "demo/feature/a")
    branch = subprocess.run(["git", "-C", started["path"], "branch", "--show-current"],
                            capture_output=True, text=True).stdout.strip()
    assert branch == "feature/a"
    with pytest.raises(AgentwireError, match="--base needs a worktree"):
        sessions.new("demo", base="main")


def test_a_failed_start_says_why(fake_claude, project):
    with pytest.raises(AgentwireError, match="model not found"):
        sessions.new("demo", options=LaunchOptions(model="broken"))
    assert not tmux.exists("demo")


def test_restart_resumes_with_the_same_options(fake_claude, project):
    sessions.new("demo", options=LaunchOptions(posture="prompted", role="orchestrator"))
    conversation = sessions.listing()[0]["conversation"]
    transcripts = paths.claude_dir() / "projects" / "demo"
    transcripts.mkdir(parents=True)
    (transcripts / f"{conversation}.jsonl").touch()

    sessions.restart("demo")
    [row] = sessions.listing()
    assert row["conversation"] == conversation
    assert (row["posture"], row["role"]) == ("prompted", "orchestrator")

    (transcripts / f"{conversation}.jsonl").unlink()  # nothing said yet: nothing to resume
    sessions.restart("demo")
    assert "--resume" not in argv(fake_claude, "demo")
