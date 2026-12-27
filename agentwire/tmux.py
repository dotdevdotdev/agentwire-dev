"""The tmux calls agentwire makes, and how it reads Claude's input box."""

from __future__ import annotations

import os
import re
import subprocess
import time

from .errors import AgentwireError

_RULE_CHAR = "─"
_PROMPT = "❯"
_SGR = re.compile(r"\x1b\[([0-9;]*)m")
_ESCAPES = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[A-Za-ln-z]")


def run(*args: str, stdin: str | None = None, check: bool = True) -> str:
    """Run ``tmux <args>`` and return its stdout.

    ``-u``: under launchd there is no locale, and tmux would then print tabs and
    non-ASCII characters in formats as underscores.
    """
    try:
        result = subprocess.run(
            ["tmux", "-u", *args], input=stdin, capture_output=True, text=True,
            errors="replace", timeout=15,
        )
    except FileNotFoundError:
        raise AgentwireError("tmux is not installed") from None
    except subprocess.TimeoutExpired:
        raise AgentwireError(f"tmux {args[0]} did not answer within 15 seconds") from None
    if check and result.returncode != 0:
        raise AgentwireError(result.stderr.strip() or f"tmux {args[0]} failed")
    return result.stdout if result.returncode == 0 else ""


def pane(session: str) -> str:
    """Target of a session's active pane. ``=`` stops tmux matching a prefix."""
    return f"={session}:"


def current_session() -> str | None:
    """The tmux session this process runs in."""
    pane_id = os.environ.get("TMUX_PANE")
    if not pane_id:
        return None
    return run("display-message", "-p", "-t", pane_id, "#{session_name}", check=False).strip() or None


def safe_name(name: str) -> str:
    """tmux silently rewrites ``.`` and ``:`` in session names; do it up front."""
    return name.replace(".", "_").replace(":", "_")


def exists(session: str) -> bool:
    try:
        return subprocess.run(
            ["tmux", "has-session", "-t", f"={session}"], capture_output=True, timeout=15,
        ).returncode == 0
    except FileNotFoundError:
        raise AgentwireError("tmux is not installed") from None


def require(session: str) -> None:
    if not exists(session):
        raise AgentwireError(f"no session named '{session}' (see `agentwire list`)")


def capture(session: str, lines: int | None = None, escapes: bool = False) -> str:
    """The visible screen, or the last *lines* lines including scrollback."""
    args = ["capture-pane", "-p", "-t", pane(session)]
    if escapes:
        args.append("-e")
    if lines:
        args += ["-S", f"-{lines}"]
    text = run(*args).rstrip()
    return "\n".join(text.split("\n")[-lines:]) if lines else text


def keys(session: str, *names: str) -> None:
    run("send-keys", "-t", pane(session), *names)


def _typed_lines(screen: str) -> list[str]:
    """Screen lines without dim text, which is Claude's suggestion, not a draft."""
    out: list[str] = []
    dim, pos = False, 0
    screen = _ESCAPES.sub("", screen)
    for match in _SGR.finditer(screen):
        if not dim:
            out.append(screen[pos:match.start()])
        else:
            out.append("\n" * screen.count("\n", pos, match.start()))
        params = match.group(1).split(";") if match.group(1) else ["0"]
        # 38;5;N / 48;2;R;G;B carry colour numbers that are not attributes.
        i = 0
        while i < len(params):
            if params[i] in ("38", "48", "58"):
                i += 3 if params[i + 1:i + 2] == ["5"] else 5
                continue
            if params[i] in ("", "0", "22"):
                dim = False
            elif params[i] == "2":
                dim = True
            i += 1
        pos = match.end()
    out.append("\n" * screen.count("\n", pos) if dim else screen[pos:])
    return "".join(out).split("\n")


def _is_rule(line: str) -> bool:
    return line.strip().startswith(_RULE_CHAR * 10)


def input_box(screen: str) -> str | None:
    """Text typed in Claude's input box; None when no box is on screen.

    *screen* must keep its colours (``capture(..., escapes=True)``). The box is
    the prompt glyph line between the last two horizontal rules. A dialog
    replaces it, so None also means "typing here would answer something".
    """
    lines = _typed_lines(screen)
    rules = [i for i, line in enumerate(lines) if _is_rule(line)]
    if len(rules) < 2:
        return None
    text = "\n".join(lines[rules[-2] + 1:rules[-1]]).lstrip()
    if not text.startswith(_PROMPT):
        return None
    return text[1:].replace("\xa0", " ").strip()


def _wait_for(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        if predicate():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.15)


def send_text(session: str, text: str) -> None:
    """Type *text* into Claude's input box and submit it, confirming both steps."""

    def box() -> str | None:
        return input_box(capture(session, escapes=True))

    if not _wait_for(lambda: box() is not None, 5):
        raise AgentwireError(
            f"'{session}' is not showing Claude's input box (a dialog, another program, or still "
            "starting), so nothing was sent. Look with `agentwire output`; answer a dialog with "
            "`agentwire send -s NAME --keys KEY`."
        )
    if box():
        raise AgentwireError(
            f"'{session}' has unsent text in its input box, so nothing was sent."
        )

    buffer = f"agentwire-{time.monotonic_ns()}"
    run("load-buffer", "-b", buffer, "-", stdin=text)
    run("paste-buffer", "-d", "-p", "-r", "-b", buffer, "-t", pane(session))
    if not _wait_for(lambda: bool(box()), 5):
        raise AgentwireError(f"the text did not appear in '{session}'; check it before retrying")
    time.sleep(0.2)
    for _ in range(4):
        keys(session, "Enter")
        if _wait_for(lambda: not box(), 1.5):
            return
    raise AgentwireError(f"the text is in '{session}' but Enter did not submit it")
