"""How the CLI and the hooks reach the running portal."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import requests

from . import paths, tmux
from .config import Config


def portal_url(config: Config) -> str:
    return f"http://127.0.0.1:{config.server.port}"


def post(config: Config, path: str, body: dict, timeout: float = 5) -> requests.Response | None:
    """POST to the portal; None when it is not running or refuses."""
    try:
        token = paths.token_file().read_text().strip()
        response = requests.post(f"{portal_url(config)}{path}", json=body, timeout=timeout,
                                 headers={"Authorization": f"Bearer {token}"})
    except (OSError, requests.RequestException):
        return None
    return response if response.ok else None


def voice_reporter(config: Config) -> Callable[[str | None], Awaitable[None]]:
    """Tells the portal when this session's voice is ``preparing``, ``speaking`` or done (None)."""
    session = tmux.current_session()

    async def report(state: str | None) -> None:
        if session:
            await asyncio.to_thread(post, config, "/api/voice", {"session": session, "state": state}, 1)

    return report
