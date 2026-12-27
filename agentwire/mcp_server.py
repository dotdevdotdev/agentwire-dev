"""MCP tools for agents: the session commands and ``say``."""

from __future__ import annotations

from typing import Literal

from mcp.server.fastmcp import FastMCP

from . import client, sessions, speech
from . import config as config_module

server = FastMCP("agentwire")


@server.tool()
def session_create(
    session: str,
    path: str | None = None,
    first_message: str | None = None,
    posture: Literal["auto", "prompted"] | None = None,
    role: Literal["worker", "orchestrator", "none"] = "worker",
    base: str | None = None,
) -> dict:
    """Start a Claude Code session in its own tmux session.

    Named project/branch, it works in that git worktree of the project, new from
    the default branch or from `base`."""
    posture = posture or config_module.load().session.default_posture
    return sessions.new(session, path=path, first_message=first_message, base=base,
                        options=sessions.LaunchOptions(posture=posture, role=role))


@server.tool()
def sessions_list() -> list[dict]:
    """List tmux sessions, with Claude's status (idle, busy or waiting on an answer) for each."""
    return sessions.listing()


@server.tool()
def session_output(session: str, lines: int = 50) -> str:
    """Read the last lines a session shows."""
    return sessions.output(session, lines)


@server.tool()
def session_send(session: str, message: str) -> str:
    """Type a message into a session and submit it. Refuses to overwrite a draft."""
    sessions.send(session, message)
    return f"Sent to {session}"


@server.tool()
def session_kill(session: str) -> str:
    """Stop a session."""
    sessions.kill(session)
    return f"Stopped {session}"


@server.tool()
async def say(text: str) -> str:
    """Speak one or two plain sentences to the user, out loud on their machine."""
    config = config_module.load()
    spoken = await speech.say(config.tts, text, client.voice_reporter(config))
    return "Spoken" if spoken else "Could not play sound"


def serve() -> None:
    server.run(transport="stdio")
