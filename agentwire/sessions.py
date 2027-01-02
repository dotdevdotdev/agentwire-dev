"""Start, list, read, type into and stop Claude Code sessions, one tmux session each."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from . import config as config_module
from . import paths, services, tmux
from .errors import AgentwireError

ROLES = ("worker", "orchestrator", "none")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
_FIELDS = ("session_name", "session_created", "session_attached", "pane_pid",
           "pane_current_path", "@agentwire")
#: tmux session option holding the LaunchOptions as JSON, so `restart` can
#: repeat them. It lives and dies with the session: no registry on disk.
_OPTION = "@agentwire"


@dataclass
class LaunchOptions:
    posture: str = "auto"
    role: str = "worker"
    model: str | None = None
    effort: str | None = None


def role_text(role: str) -> str:
    return "" if role == "none" else (paths.PACKAGE_DIR / "roles" / f"{role}.md").read_text().strip()


def claude_command(name: str, options: LaunchOptions, *, worktree: str | None = None,
                   resume: str | None = None, first_message: str | None = None) -> list[str]:
    """The ``claude`` command line. Its permission rules are the user's own: none are added."""
    claude = shutil.which("claude")
    if not claude:
        raise AgentwireError("Claude Code is not installed (`claude` is not on PATH)")
    command = [claude, "--name", name,
               "--permission-mode", config_module.POSTURES[options.posture]]
    if options.model:
        command += ["--model", options.model]
    if options.effort:
        command += ["--effort", options.effort]
    if worktree:
        command += ["--worktree", worktree]
    if resume:
        command += ["--resume", resume]
    if text := role_text(options.role):
        command += ["--append-system-prompt", text]
    if first_message:
        command += ["--", first_message]
    return command


def _launch(name: str, cwd: Path, command: list[str]) -> None:
    """Run *command* in a new detached tmux session.

    It goes through a script file because tmux caps a command at 16 KB, which a
    long first message exceeds. The login shell gives Claude the user's PATH.
    """
    directory = paths.home() / "launch"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    script = directory / f"{time.time_ns()}.sh"
    script.touch(mode=0o600)
    script.write_text(
        f"rm -f {shlex.quote(str(script))}\n"
        "unset CLAUDECODE\n"
        # Wrap wide tables: the portal cannot scroll them sideways.
        "export CLAUDE_CODE_HORIZONTAL_SCROLL=0\n"
        f"{shlex.join(command)} || {{\n"
        "  printf '\\nClaude Code exited with status %s. Press Enter to close.\\n' \"$?\"\n"
        "  read -r _\n"
        "}\n"
    )
    shell = os.environ.get("SHELL") or "/bin/sh"
    try:
        tmux.run("new-session", "-d", "-s", name, "-c", str(cwd), *services.environment(),
                 shlex.join([shell, "-lic", f"exec /bin/sh {shlex.quote(str(script))}"]))
    except AgentwireError:
        script.unlink(missing_ok=True)
        raise


def _await_start(name: str, timeout: float) -> str:
    """``ready`` (input box up), ``waiting`` (a dialog wants an answer) or ``starting``."""
    deadline = time.monotonic() + timeout
    screen = ""
    while time.monotonic() < deadline:
        time.sleep(0.4)
        if not tmux.exists(name):
            raise AgentwireError(f"'{name}' closed as soon as it started")
        screen = tmux.capture(name, escapes=True)
        if tmux.input_box(screen) is not None:
            return "ready"
        plain = tmux.capture(name)
        if "Claude Code exited with status" in plain:
            tmux.run("kill-session", "-t", f"={name}", check=False)
            raise AgentwireError(f"Claude Code did not start:\n{plain.strip()}")
        if "enter to confirm" in plain.lower():
            return "waiting"
    return "starting"


def _checkout_from(repo: Path, name: str, base: str) -> Path:
    """A worktree branched from *base*, which ``claude --worktree`` cannot do."""
    path = repo / ".claude" / "worktrees" / name.replace("/", "+")
    git = ["git", "-C", str(repo)]
    subprocess.run([*git, "fetch", "--quiet", "origin", base], capture_output=True)
    remote = subprocess.run([*git, "rev-parse", "--verify", "--quiet", f"origin/{base}^{{commit}}"],
                            capture_output=True)
    start = f"origin/{base}" if remote.returncode == 0 else base
    result = subprocess.run([*git, "worktree", "add", "--no-track", "-b", name, str(path), start],
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise AgentwireError(f"git could not create the worktree: {result.stderr.strip()}")
    return path


def new(name: str, *, path: str | None = None, options: LaunchOptions | None = None,
        base: str | None = None, resume: str | None = None,
        first_message: str | None = None, force: bool = False,
        allow_shared_dir: bool = False, wait: float = 20) -> dict:
    """Start a session. One named ``project/branch`` works in that worktree of the project."""
    config = config_module.load()
    options = options or LaunchOptions(posture=config.session.default_posture)
    name = tmux.safe_name(name.strip())
    if not name or name.startswith(("-", "=")):
        raise AgentwireError(f"'{name}' is not a usable session name")

    project, _, worktree = name.partition("/")
    if base and not worktree:
        raise AgentwireError("--base needs a worktree: name the session project/branch")
    cwd = Path(path).expanduser().resolve() if path else config.projects.path / project
    if not cwd.is_dir():
        raise AgentwireError(f"no such directory: {cwd}")

    running = tmux.exists(name)
    if running and not force:
        raise AgentwireError(f"session '{name}' already exists (--force replaces it)")
    if not worktree and not allow_shared_dir:
        sharing = [s["name"] for s in listing() if s["name"] != name and s["status"]
                   and Path(s["path"]) == cwd]
        if sharing:
            raise AgentwireError(
                f"{', '.join(sharing)} already runs in {cwd}, and two sessions there would edit the "
                "same files. Name the session project/branch for a worktree, or pass --allow-shared-dir."
            )
    if running:
        kill(name)
    if base:
        cwd, worktree = _checkout_from(cwd, worktree, base), ""

    _launch(name, cwd, claude_command(name, options, worktree=worktree, resume=resume,
                                      first_message=first_message))
    tmux.run("set-option", "-t", f"={name}:", _OPTION, json.dumps(asdict(options)), check=False)
    return {"session": name, "path": str(cwd),
            **asdict(options), "state": _await_start(name, wait)}


def _claude_processes() -> list[dict]:
    """What Claude Code reports about its running sessions."""
    claude = shutil.which("claude")
    if not claude:
        return []
    try:
        result = subprocess.run([claude, "agents", "--json"], capture_output=True, text=True,
                                timeout=15, stdin=subprocess.DEVNULL)
        rows = json.loads(result.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        return []
    return [row for row in rows if isinstance(row, dict) and row.get("pid")]


def _parents() -> dict[int, int]:
    table = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True).stdout
    return {int(pid): int(ppid) for pid, ppid in (line.split() for line in table.splitlines())}


def _claude_by_pane(pane_pids: set[int]) -> dict[int, dict]:
    """Claude's report for each tmux pane, matched through the process tree."""
    found: dict[int, dict] = {}
    processes = _claude_processes()
    parents = _parents() if processes else {}
    for process in processes:
        pid = process["pid"]
        while pid and pid not in pane_pids:
            pid = parents.get(pid, 0)
        if pid:
            found[pid] = process
    return found


def listing() -> list[dict]:
    """Every tmux session, with Claude's status for the ones running Claude."""
    config = config_module.load()
    output = tmux.run("list-sessions", "-F", "\t".join(f"#{{{f}}}" for f in _FIELDS), check=False)
    rows = [line.split("\t") for line in output.splitlines()]
    rows = [row for row in rows if len(row) == len(_FIELDS)]
    claude = _claude_by_pane({int(row[3]) for row in rows})
    sessions = []
    for name, created, attached, pid, path, saved in rows:
        report = claude.get(int(pid), {})
        options = json.loads(saved) if saved else {}
        sessions.append({
            "name": name,
            "status": report.get("status"),  # idle, busy or waiting (on an answer)
            "waiting_for": report.get("waitingFor"),
            "path": report.get("cwd") or path,
            "created": int(created),
            "attached": int(attached),
            "posture": options.get("posture"),
            "role": options.get("role"),
            "conversation": report.get("sessionId"),
            "service": name in config.service_sessions,
        })
    return sorted(sessions, key=lambda s: s["name"])


def output(name: str, lines: int = 50) -> str:
    tmux.require(name)
    return tmux.capture(name, lines)


def send(name: str, text: str) -> None:
    tmux.require(name)
    if not text.strip():
        raise AgentwireError("nothing to send")
    tmux.send_text(name, text)


def send_keys(name: str, names: list[str]) -> None:
    tmux.require(name)
    for key in names:
        tmux.keys(name, key)
        time.sleep(0.2)


def kill(name: str, *, force: bool = False, timeout: float = 10) -> None:
    """``/exit`` when Claude is at an empty input box, then close the tmux session.

    A worktree is always kept: removing it is ``agentwire worktree tidy``'s job.
    """
    tmux.require(name)
    if not force and tmux.input_box(tmux.capture(name, escapes=True)) == "":
        tmux.keys(name, "-l", "/exit")
        time.sleep(0.3)
        tmux.keys(name, "Enter")
        deadline = time.monotonic() + timeout
        while tmux.exists(name) and time.monotonic() < deadline:
            if "❯ 1. Keep worktree" in tmux.run("capture-pane", "-p", "-t", tmux.pane(name), check=False):
                tmux.keys(name, "Enter")
            time.sleep(0.3)
    tmux.run("kill-session", "-t", f"={name}", check=False)
    if tmux.exists(name):
        raise AgentwireError(f"tmux could not close '{name}'")


def restart(name: str) -> dict:
    """Relaunch a session on the same conversation, with the options it started with."""
    tmux.require(name)
    session = next(s for s in listing() if s["name"] == name)
    if not session["conversation"]:
        raise AgentwireError(f"Claude Code is not running in '{name}', so there is nothing to resume")
    # A conversation with no messages yet was never saved, and cannot be resumed.
    recorded = any((paths.claude_dir() / "projects").glob(f"*/{session['conversation']}.jsonl"))
    saved = tmux.run("show-options", "-qv", "-t", tmux.pane(name), _OPTION, check=False).strip()
    options = LaunchOptions(**json.loads(saved)) if saved else None
    kill(name)
    return new(name, path=session["path"], options=options, resume=session["conversation"] if recorded else None,
               allow_shared_dir=True)
