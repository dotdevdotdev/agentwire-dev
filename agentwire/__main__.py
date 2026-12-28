"""The ``agentwire`` command."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import webbrowser
from functools import partial

from . import (
    __version__,
    auth,
    client,
    doctor,
    hooks,
    installer,
    services,
    sessions,
    speech,
    tmux,
    worktrees,
)
from . import config as config_module
from .errors import AgentwireError


def _result(args: argparse.Namespace, data: dict, text: str) -> None:
    print(json.dumps({"success": True, **data}, indent=2) if args.json else text)


def _age(created: int) -> str:
    minutes = max(0, int(time.time()) - created) // 60
    if minutes < 60:
        return f"{minutes}m"
    return f"{minutes // 60}h" if minutes < 48 * 60 else f"{minutes // 1440}d"


def _table(rows: list[tuple[str, ...]]) -> str:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return "\n".join("  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip() for row in rows)


# --- sessions ------------------------------------------------------------------


def cmd_new(args: argparse.Namespace) -> None:
    posture = args.posture or config_module.load().session.default_posture
    result = sessions.new(
        args.session, path=args.path, base=args.base, resume=args.resume,
        first_message=args.first_message, force=args.force, allow_shared_dir=args.allow_shared_dir,
        options=sessions.LaunchOptions(posture, args.role, args.model, args.effort),
    )
    note = {
        "ready": "",
        "waiting": "\nIt is waiting for an answer in the terminal (probably whether to trust the folder).",
        "starting": "\nClaude is still starting.",
    }[result["state"]]
    _result(args, result, f"Started '{result['session']}' in {result['path']}{note}\n"
                          f"Attach: tmux attach -t {result['session']}")


def cmd_list(args: argparse.Namespace) -> None:
    rows = [s for s in sessions.listing() if not (args.sessions and s["service"])]
    text = _table([("NAME", "STATUS", "UP", "PATH")] + [
        (s["name"], "service" if s["service"] else s["status"] or "-", _age(s["created"]), s["path"])
        for s in rows]) if rows else "No sessions."
    _result(args, {"sessions": rows}, text)


def cmd_output(args: argparse.Namespace) -> None:
    text = sessions.output(args.session, args.lines)
    _result(args, {"session": args.session, "output": text}, text)


def cmd_send(args: argparse.Namespace) -> None:
    text = " ".join(args.prompt)
    if bool(args.keys) == bool(text):
        raise AgentwireError("give a message to send, or --keys KEY..., not both")
    if args.keys:
        sessions.send_keys(args.session, args.keys)
    else:
        sessions.send(args.session, text)
    _result(args, {"session": args.session}, f"Sent to '{args.session}'")


def cmd_kill(args: argparse.Namespace) -> None:
    sessions.kill(args.session, force=args.force)
    _result(args, {"session": args.session}, f"Stopped '{args.session}'")


def cmd_restart(args: argparse.Namespace) -> None:
    result = sessions.restart(args.session)
    _result(args, result, f"Restarted '{args.session}' on the same conversation")


# --- worktrees -----------------------------------------------------------------


def _describe(row: dict) -> tuple[str, ...]:
    return row["path"], row["branch"] or "(no branch)", row["keep"] or "finished"


def cmd_worktree_list(args: argparse.Namespace) -> None:
    rows = worktrees.listing(args.project)
    text = _table([("PATH", "BRANCH", "STATE"), *map(_describe, rows)]) if rows else "No worktrees."
    _result(args, {"worktrees": rows}, text)


def cmd_worktree_tidy(args: argparse.Namespace) -> int:
    result = worktrees.tidy(args.project, apply=args.yes)
    lines = [f"Kept: {row['path']}: {row['keep']}" for row in result["kept"]]
    if args.yes:
        lines += [f"Removed: {path}" for path in result["removed"]]
        lines += [f"Failed: {error}" for error in result["failed"]]
    else:
        lines += [f"Finished: {row['path']}" for row in result["finished"]]
        if result["finished"]:
            lines.append("Nothing removed. Run again with --yes to remove the finished ones.")
    _result(args, result, "\n".join(lines) or "No worktrees.")
    return 1 if result["failed"] else 0


# --- portal and voice ------------------------------------------------------------


def _start_voice(config: config_module.Config) -> str:
    tts = config.tts
    if not tts.enabled:
        return "Voice is off (tts.enabled is false)."
    if tts.url:
        return f"Voice: your server at {tts.url}"
    started = services.start(tts.session_name, "voice", "serve")
    return "Voice starting (the first start downloads about 200 MB)." if started else "Voice already running."


def cmd_portal(args: argparse.Namespace) -> int:
    config = config_module.load()
    url = client.portal_url(config).replace("127.0.0.1", "localhost")
    session = config.server.session_name
    if args.action == "serve":
        from . import portal

        portal.serve(config.server.port, config.server.allowed_host)
        return 0
    if args.action in ("stop", "restart"):
        print("Portal stopped." if services.stop(session) else "Portal was not running.")
    if args.action in ("start", "restart"):
        started = services.start(session, "portal", "serve")
        if not services.wait_healthy(client.portal_url(config)):
            raise AgentwireError(f"the portal did not come up; look with `agentwire output -s {session}`")
        print(f"Portal {'running' if started else 'already running'} on {url}")
        print(_start_voice(config))
    if args.action == "status":
        up = services.healthy(client.portal_url(config))
        print(f"Portal {'running on ' + url if up else 'not running'}")
        return 0 if up else 1
    if args.action == "open":
        if not services.healthy(client.portal_url(config)):
            raise AgentwireError("the portal is not running (`agentwire portal start`)")
        webbrowser.open(f"{url}/#token={auth.ensure_token()}")
    if args.action == "token":
        print(auth.rotate_token() if args.rotate else auth.ensure_token())
        if args.rotate:
            print("Restart the portal to use it: agentwire portal restart", file=sys.stderr)
    return 0


def cmd_voice(args: argparse.Namespace) -> int:
    config = config_module.load()
    if args.action == "serve":
        from .tts import server

        server.serve(config.tts.port)
    elif args.action == "start":
        print(_start_voice(config))
    elif args.action == "stop":
        print("Voice stopped." if services.stop(config.tts.session_name) else "Voice was not running.")
    else:
        up = services.healthy(config.tts.base_url)
        print(f"Voice {'running at ' + config.tts.base_url if up else 'not running'}")
        return 0 if up else 1
    return 0


def cmd_say(args: argparse.Namespace) -> None:
    config = config_module.load()
    if args.voice:
        config.tts.voice = args.voice
    options = {"speaker": config.alerts.speaker, "share": partial(client.alert_devices, config)} if args.alert else {}
    if not asyncio.run(speech.say(config.tts, " ".join(args.text), client.voice_reporter(config), **options)):
        raise AgentwireError("nothing on this machine could play the sound")


# --- setup -----------------------------------------------------------------------


def cmd_hooks(args: argparse.Namespace) -> None:
    print("\n".join(installer.install() if args.action == "install" else installer.uninstall()))


def cmd_doctor(args: argparse.Namespace) -> int:
    failed = 0
    for ok, what, fix in doctor.checks():
        print(f"ok    {what}" if ok else f"FAIL  {what}\n      fix: {fix}")
        failed += not ok
    return 1 if failed else 0


def cmd_mcp(_: argparse.Namespace) -> None:
    from . import mcp_server

    mcp_server.serve()


# --- parser ----------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentwire", description="Claude Code sessions in tmux, watched from a local portal.")
    parser.add_argument("--version", action="version", version=f"agentwire {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name: str, handler, text: str, *, session: str = "", as_json: bool = True, to=commands):
        command = to.add_parser(name, help=text, description=text)
        command.set_defaults(handler=handler)
        if session:
            command.add_argument("-s", "--session", required=True, help=session)
        if as_json:
            command.add_argument("--json", action="store_true", help="print JSON")
        return command

    new = add("new", cmd_new, "Start a Claude Code session in tmux",
              session="session name; project/branch works in a git worktree of the project")
    new.add_argument("-p", "--path", help="directory (default: the project of that name)")
    new.add_argument("-f", "--force", action="store_true", help="replace a session of the same name")
    new.add_argument("--posture", choices=config_module.POSTURES,
                     help="auto: Claude Code's safety check decides; prompted: it asks you")
    new.add_argument("--role", choices=sessions.ROLES, default="worker")
    new.add_argument("--first-message", metavar="TEXT", help="what Claude starts working on")
    new.add_argument("--base", metavar="BRANCH", help="with a project/branch name: the branch its new worktree starts from")
    new.add_argument("--allow-shared-dir", action="store_true",
                     help="start even if another session works in that directory")
    new.add_argument("--resume", metavar="ID", help="continue an earlier conversation")
    new.add_argument("--model")
    new.add_argument("--effort", choices=sessions.EFFORTS)

    add("list", cmd_list, "List sessions").add_argument(
        "--sessions", action="store_true", help="leave out agentwire's own services")
    add("output", cmd_output, "Read what a session shows", session="session name").add_argument(
        "-n", "--lines", type=int, default=50)
    send = add("send", cmd_send, "Type a message into a session and submit it", session="session name")
    send.add_argument("prompt", nargs="*")
    send.add_argument("--keys", nargs="+", metavar="KEY", help="press tmux keys instead, e.g. Enter")
    add("kill", cmd_kill, "Stop a session", session="session name").add_argument(
        "-f", "--force", action="store_true", help="don't let Claude exit cleanly first")
    add("restart", cmd_restart, "Restart a session on the same conversation", session="session name")

    tree = commands.add_parser("worktree", help="List and tidy git worktrees")
    actions = tree.add_subparsers(dest="action", required=True)
    for command in (
        add("list", cmd_worktree_list, "List linked worktrees and why each is kept", to=actions),
        tidy := add("tidy", cmd_worktree_tidy, "Find finished worktrees; --yes removes them", to=actions),
    ):
        command.add_argument("-p", "--project", help="one project (default: all of them)")
    tidy.add_argument("--yes", action="store_true", help="remove them, with their local branches")

    portal = add("portal", cmd_portal, "The browser portal, on this machine only", as_json=False)
    portal.add_argument("action", choices=("start", "stop", "restart", "status", "open", "token", "serve"))
    portal.add_argument("--rotate", action="store_true", help="with token: replace it")

    voice = add("voice", cmd_voice, "The voice that speaks alerts", as_json=False)
    voice.add_argument("action", choices=("start", "stop", "status", "serve"))
    say = add("say", cmd_say, "Speak text on this machine", as_json=False)
    say.add_argument("text", nargs="+")
    say.add_argument("-v", "--voice")
    say.add_argument("--alert", action="store_true",
                     help="also on devices that turned alerts on in the portal")

    hook = add("hooks", cmd_hooks, "Connect alerts and skills to Claude Code", as_json=False)
    hook.add_argument("action", choices=("install", "uninstall"))
    add("hook", lambda _: hooks.main(), "Called by Claude Code, not by you", as_json=False)
    add("mcp", cmd_mcp, "MCP server for agents (stdio)", as_json=False)
    add("doctor", cmd_doctor, "Check the installation", as_json=False)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if getattr(args, "session", None):
        args.session = tmux.safe_name(args.session)
    try:
        return args.handler(args) or 0
    except AgentwireError as e:
        if getattr(args, "json", False):
            print(json.dumps({"success": False, "error": str(e)}))
        else:
            print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
