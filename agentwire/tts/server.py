"""The Kokoro voice as a small local server.

A process of its own because loading and running the model holds Python's lock
for seconds at a time, which would freeze every terminal in the portal.
"""

from __future__ import annotations

import asyncio

from aiohttp import web

from .kokoro import VOICES, Kokoro

_STATE = web.AppKey("state", dict)
_LOCK = web.AppKey("lock", asyncio.Lock)
_MAX_CHARS = 2000


async def _load(app: web.Application) -> None:
    async def warm_up() -> None:
        try:
            app[_STATE]["voice"] = await asyncio.to_thread(Kokoro)
            app[_STATE]["status"] = "ok"
        except Exception as e:
            app[_STATE].update(status="failed", error=str(e))
            print(f"Kokoro failed to load: {e}", flush=True)

    app[_STATE]["task"] = asyncio.create_task(warm_up())


async def _health(request: web.Request) -> web.Response:
    state = request.app[_STATE]
    return web.json_response({k: state[k] for k in ("status", "error") if k in state})


async def _voices(_: web.Request) -> web.Response:
    return web.json_response({"voices": list(VOICES)})


async def _tts(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        text = str(body["text"]).strip()[:_MAX_CHARS]
    except (ValueError, KeyError, TypeError):
        text = ""
    if not text:
        raise web.HTTPBadRequest(text="text is required")
    voice = request.app[_STATE].get("voice")
    if voice is None:
        raise web.HTTPServiceUnavailable(text="the voice model is still loading")
    async with request.app[_LOCK]:
        audio = await asyncio.to_thread(voice.wav, text, body.get("voice"))
    return web.Response(body=audio, content_type="audio/wav")


def create_app() -> web.Application:
    app = web.Application()
    app[_STATE] = {"status": "loading"}
    app[_LOCK] = asyncio.Lock()
    app.on_startup.append(_load)
    app.add_routes([web.get("/health", _health), web.get("/voices", _voices), web.post("/tts", _tts)])
    return app


def serve(port: int) -> None:
    web.run_app(create_app(), host="127.0.0.1", port=port, print=None)
