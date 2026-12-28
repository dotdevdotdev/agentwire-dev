"""The browser portal: session list, live terminals, start/stop, permission prompts."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import logging
from dataclasses import dataclass, field

from aiohttp import WSMsgType, web

from . import __version__, auth, paths, push, sessions, terminal, tmux
from . import config as config_module
from .devices import Devices
from .errors import AgentwireError

logger = logging.getLogger(__name__)

#: Loopback only, and deliberately not configurable: the portal is a shell.
HOST = "127.0.0.1"
_POLL_SECONDS = 1
_MAX_WAIT = 300
#: Forget a voice whose process died without saying it was done.
_MAX_VOICE_SECONDS = 60
#: An alert carries its sound: about a minute of it at most.
_MAX_BODY = 8 << 20


@dataclass
class _Prompt:
    id: int
    session: str
    text: str
    tool: str
    input: dict
    answer: asyncio.Future = field(repr=False)
    #: Claude has been seen waiting on it (the hook runs just before the dialog).
    shown: bool = False

    def public(self) -> dict:
        return {k: getattr(self, k) for k in ("id", "session", "text", "tool", "input")}


async def _body(request: web.Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="expected a JSON object")
    return body


@web.middleware
async def _errors(request: web.Request, handler):
    """An AgentwireError is the user's to read, not a server fault."""
    try:
        return await handler(request)
    except AgentwireError as e:
        return web.json_response({"error": str(e)}, status=400)


class Portal:
    def __init__(self) -> None:
        self.browsers: set[web.WebSocketResponse] = set()
        self.terminals: set[web.WebSocketResponse] = set()
        self.devices = Devices()
        self.prompts: dict[int, _Prompt] = {}
        self.voices: dict[str, str] = {}  # session -> preparing or speaking
        self.voice_timers: dict[str, asyncio.TimerHandle] = {}
        self.ids = itertools.count(1)
        self.last: list[dict] | None = None
        self.wake = asyncio.Event()

    # --- live updates -----------------------------------------------------

    async def _broadcast(self, message: dict) -> None:
        await asyncio.gather(*(ws.send_json(message) for ws in self.browsers), return_exceptions=True)

    async def _refresh(self) -> None:
        current = await asyncio.to_thread(sessions.listing)
        if current != self.last:
            self.last = current
            await self._broadcast({"sessions": current})
        self._drop_answered({s["name"]: s["status"] for s in current})

    def _drop_answered(self, status: dict[str, str | None]) -> None:
        """Let go of prompts answered in the terminal; Claude leaves the hook running."""
        for prompt in self.prompts.values():
            now = status.get(prompt.session)
            if now == "waiting":
                prompt.shown = True
            elif (prompt.shown or now == "idle") and not prompt.answer.done():
                prompt.answer.set_result(None)

    async def _send_prompts(self) -> None:
        await self._broadcast({"prompts": [p.public() for p in self.prompts.values()]})

    async def poll(self) -> None:
        """Watch tmux, but only while a browser is looking."""
        while True:
            if self.browsers:
                try:
                    await self._refresh()
                except Exception:
                    logger.exception("could not list sessions")
            self.wake.clear()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.wake.wait(), _POLL_SECONDS)

    async def events(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(protocols=(auth.WS_PROTOCOL,), heartbeat=20)
        await ws.prepare(request)
        try:
            self.last = await asyncio.to_thread(sessions.listing)
            await ws.send_json({"sessions": self.last, "voices": self.voices,
                                "prompts": [p.public() for p in self.prompts.values()]})
            self.browsers.add(ws)
            async for message in ws:
                if message.type == WSMsgType.TEXT:
                    self.devices.heard(ws, message.json())
        finally:
            self.browsers.discard(ws)
            self.devices.pages.pop(ws, None)
        return ws

    async def _set_voice(self, session: str, state: str | None) -> None:
        if timer := self.voice_timers.pop(session, None):
            timer.cancel()
        self.voices.pop(session, None)
        if state:
            self.voices[session] = state
            self.voice_timers[session] = asyncio.get_running_loop().call_later(
                _MAX_VOICE_SECONDS, lambda: asyncio.ensure_future(self._set_voice(session, None)))
        await self._broadcast({"voices": self.voices})

    async def voice(self, request: web.Request) -> web.Response:
        body = await _body(request)
        session, state = body.get("session"), body.get("state")
        if not isinstance(session, str) or state not in ("preparing", "speaking", None):
            raise web.HTTPBadRequest(text="expected a session and a state")
        await self._set_voice(session, state)
        return web.json_response({})

    # --- alerts on other devices ------------------------------------------

    async def alert(self, request: web.Request) -> web.Response:
        body = await _body(request)
        session, text, audio = (body.get(k) for k in ("session", "text", "audio"))
        if not isinstance(session, str) or not isinstance(text, str) or not isinstance(audio, str | None):
            raise web.HTTPBadRequest(text="expected a session, a text and perhaps audio")
        return web.json_response(await self.devices.alert(session, text, audio))

    async def push_key(self, _: web.Request) -> web.Response:
        return web.json_response({"key": push.public_key()})

    async def push_on(self, request: web.Request) -> web.Response:
        push.subscribe(request.match_info["device"], await _body(request))
        return web.json_response({})

    async def push_off(self, request: web.Request) -> web.Response:
        push.unsubscribe(request.match_info["device"])
        return web.json_response({})

    # --- sessions ---------------------------------------------------------

    async def list_sessions(self, _: web.Request) -> web.Response:
        return web.json_response({"sessions": await asyncio.to_thread(sessions.listing)})

    async def list_projects(self, _: web.Request) -> web.Response:
        root = config_module.load().projects.path
        names = sorted(p.name for p in root.iterdir() if p.is_dir() and p.name[0] != ".") \
            if root.is_dir() else []
        return web.json_response({"projects": names})

    async def start_session(self, request: web.Request) -> web.Response:
        body = await _body(request)
        config = config_module.load()
        text = {k: str(v).strip() for k, v in body.items() if v}
        project = text.get("project", "")
        if not project or "/" in project or project.startswith("."):
            raise AgentwireError("choose a project")
        posture = text.get("posture", config.session.default_posture)
        role = text.get("role", "worker")
        if posture not in config_module.POSTURES or role not in sessions.ROLES:
            raise AgentwireError("unknown posture or role")
        result = await asyncio.to_thread(
            sessions.new, text.get("name") or project,
            path=str(config.projects.path / project),
            first_message=text.get("first_message"),
            options=sessions.LaunchOptions(posture=posture, role=role),
        )
        await self._refresh()
        return web.json_response(result)

    async def stop_session(self, request: web.Request) -> web.Response:
        name = request.match_info["name"]
        if name == config_module.load().server.session_name:
            raise AgentwireError("that is this portal; stop it with `agentwire portal stop`")
        await asyncio.to_thread(sessions.kill, name)
        await self._refresh()
        return web.json_response({"session": name})

    async def open_terminal(self, request: web.Request) -> web.WebSocketResponse:
        name = request.match_info["name"]
        ws = web.WebSocketResponse(protocols=(auth.WS_PROTOCOL,), heartbeat=20, max_msg_size=1 << 20)
        await ws.prepare(request)
        if not await asyncio.to_thread(tmux.exists, name):
            await ws.close(code=4404, message=b"session ended")
            return ws
        self.terminals.add(ws)
        try:
            await terminal.bridge(ws, name, int(request.query.get("cols", 80)),
                                  int(request.query.get("rows", 24)))
            if not ws.closed and not await asyncio.to_thread(tmux.exists, name):
                await ws.close(code=4404, message=b"session ended")
        finally:
            self.terminals.discard(ws)
            await ws.close()
        return ws

    # --- permission prompts -----------------------------------------------

    async def ask(self, request: web.Request) -> web.Response:
        """Hold the hook's request open until someone clicks, or its wait is over."""
        body = await _body(request)
        wait = min(float(body.get("wait") or 0), _MAX_WAIT)
        if not wait or not self.browsers:
            return web.json_response({"behavior": None})
        prompt = _Prompt(next(self.ids), str(body.get("session")), str(body.get("text")),
                         str(body.get("tool")), body.get("input") or {},
                         asyncio.get_running_loop().create_future())
        self.prompts[prompt.id] = prompt
        self.wake.set()
        try:
            await self._send_prompts()
            behavior = await asyncio.wait_for(prompt.answer, wait)
        except asyncio.TimeoutError:
            behavior = None
        finally:  # also when the hook goes away, because its session was stopped
            self.prompts.pop(prompt.id, None)
            await asyncio.shield(self._send_prompts())
        return web.json_response({"behavior": behavior})

    async def answer(self, request: web.Request) -> web.Response:
        behavior = (await _body(request)).get("behavior")
        if behavior not in ("allow", "deny"):
            raise AgentwireError("behavior must be allow or deny")
        prompt = self.prompts.get(int(request.match_info["id"]))
        if prompt is None or prompt.answer.done():
            raise AgentwireError("that prompt is no longer waiting; answer it in the terminal")
        prompt.answer.set_result(behavior)
        return web.json_response({"behavior": behavior})

    # --- app --------------------------------------------------------------

    async def _lifetime(self, _: web.Application):
        task = asyncio.create_task(self.poll())
        yield
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def _close_sockets(self, _: web.Application) -> None:
        for ws in [*self.browsers, *self.terminals]:
            await ws.close()

    def app(self, token: str, allowed_host: str | None = None) -> web.Application:
        app = web.Application(middlewares=[auth.middleware(token, allowed_host), _errors],
                              client_max_size=_MAX_BODY)
        app.on_response_prepare.append(auth.add_headers)
        app.cleanup_ctx.append(self._lifetime)
        app.on_shutdown.append(self._close_sockets)
        app.add_routes([
            web.get("/", _index),
            web.get("/health", _health),
            web.static("/static", paths.PACKAGE_DIR / "static"),
            web.get("/api/sessions", self.list_sessions),
            web.post("/api/sessions", self.start_session),
            web.delete("/api/sessions/{name:.+}", self.stop_session),
            web.get("/api/projects", self.list_projects),
            web.post("/api/voice", self.voice),
            web.post("/api/alerts", self.alert),
            web.get("/api/push", self.push_key),
            web.put("/api/push/{device}", self.push_on),
            web.delete("/api/push/{device}", self.push_off),
            web.post("/api/permissions", self.ask),
            web.post(r"/api/permissions/{id:\d+}", self.answer),
            web.get("/ws/events", self.events),
            web.get("/ws/terminal/{name:.+}", self.open_terminal),
        ])
        return app


async def _index(_: web.Request) -> web.FileResponse:
    return web.FileResponse(paths.PACKAGE_DIR / "static" / "index.html")


async def _health(_: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "version": __version__})


def serve(port: int, allowed_host: str | None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    web.run_app(Portal().app(auth.ensure_token(), allowed_host), host=HOST, port=port,
                # Lets `ask` notice that a hook hung up.
                handler_cancellation=True,
                print=lambda _: print(f"AgentWire portal on http://localhost:{port}", flush=True))
