"""How the CLI and the hooks reach the running portal."""

from __future__ import annotations

import requests

from . import paths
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
