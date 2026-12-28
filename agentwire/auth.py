"""Who may talk to the portal: this machine, holding the token.

``server.allowed_host`` adds one name, for `tailscale serve` running here.

The portal gives whoever reaches it a terminal, so it binds loopback only and
every request that does anything needs the token. The Host and Origin checks
stop a web page you happen to visit from using your browser to reach it.
"""

from __future__ import annotations

import hmac
import os
import secrets
from urllib.parse import urlsplit

from aiohttp import web

from . import paths

WS_PROTOCOL = "agentwire"
_WS_TOKEN_PREFIX = "agentwire.bearer."
_LOCAL_NAMES = {"localhost", "127.0.0.1"}

#: xterm.js comes from jsdelivr and is pinned by hash in index.html.
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self' https://cdn.jsdelivr.net",
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net",
    "img-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'none'",
])


def _write_token(token: str) -> str:
    path = paths.token_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}")
    with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(token + "\n")
    temporary.replace(path)
    return token


def rotate_token() -> str:
    return _write_token(secrets.token_urlsafe(32))


def ensure_token() -> str:
    try:
        token = paths.token_file().read_text().strip()
    except FileNotFoundError:
        token = ""
    return token or rotate_token()


def _presented_token(request: web.Request) -> str:
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        return header.removeprefix("Bearer ")
    for offered in request.headers.get("Sec-WebSocket-Protocol", "").split(","):
        if offered.strip().startswith(_WS_TOKEN_PREFIX):
            return offered.strip().removeprefix(_WS_TOKEN_PREFIX)
    return ""


def _is_public(request: web.Request) -> bool:
    return request.method == "GET" and (
        request.path in ("/", "/health") or request.path.startswith("/static/"))


def _expected_origin(host: str, allowed_host: str | None) -> str | None:
    """The only Origin a page served under *host* can have; None if we don't go by that name."""
    if allowed_host and host.lower() == allowed_host:
        return f"https://{allowed_host}"  # `tailscale serve` adds the TLS
    if urlsplit(f"//{host}").hostname in _LOCAL_NAMES:
        return f"http://{host}"
    return None


def middleware(token: str, allowed_host: str | None):
    @web.middleware
    async def check(request: web.Request, handler):
        expected = _expected_origin(request.host, allowed_host)
        if expected is None:
            raise web.HTTPForbidden(text="unknown host")
        origin = request.headers.get("Origin")
        if origin and origin != expected:
            raise web.HTTPForbidden(text="origin not allowed")
        if not _is_public(request) and not hmac.compare_digest(
                _presented_token(request).encode(), token.encode()):
            raise web.HTTPUnauthorized(text="missing or wrong token")
        return await handler(request)

    return check


async def add_headers(_: web.Request, response: web.StreamResponse) -> None:
    response.headers.setdefault("Content-Security-Policy", CSP)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    # Never serve yesterday's page or script after an upgrade.
    response.headers.setdefault("Cache-Control", "no-cache")
