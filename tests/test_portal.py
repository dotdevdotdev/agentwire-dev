import asyncio
import json

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

from agentwire import auth, portal, sessions, tmux

TOKEN = "secret-token"
BEARER = {"Authorization": f"Bearer {TOKEN}"}
WS = ("agentwire", f"agentwire.bearer.{TOKEN}")


@pytest.fixture
async def client():
    server = TestServer(portal.Portal().app(TOKEN))
    async with TestClient(server, headers=BEARER) as client:
        # What portal.serve passes to run_app.
        server.handler.handler_cancellation = True
        yield client


async def until(ws, key, wanted):
    """The first *key* update that satisfies *wanted*."""
    while True:
        update = await ws.receive_json(timeout=10)
        if key in update and wanted(update[key]):
            return update[key]


async def test_who_may_talk_to_it(client):
    port = client.port
    anonymous = {"Authorization": ""}
    cases = [
        ("/health", anonymous, 200),
        ("/", anonymous, 200),
        ("/static/app.js", anonymous, 200),
        ("/api/projects", {}, 200),
        ("/api/projects", anonymous, 401),
        ("/api/projects", {"Authorization": "Bearer wrong"}, 401),
        ("/ws/terminal/demo", anonymous, 401),
        ("/ws/events", anonymous, 401),
        ("/api/projects", {"Origin": f"http://127.0.0.1:{port}"}, 200),
        ("/api/projects", {"Origin": "http://evil.example"}, 403),
        ("/api/projects", {"Origin": "http://localhost:3000"}, 403),
        ("/", {"Host": "evil.example"}, 403),  # DNS rebinding
        ("/static/../auth.py", {}, 404),
    ]
    got = [(path, headers, (await client.get(path, headers=headers)).status) for path, headers, _ in cases]
    assert got == cases


async def test_one_extra_host_over_https():
    host = "mymac.tailnet-xxxx.ts.net"
    cases = [
        ("/api/projects", host, f"https://{host}", 200),
        ("/api/projects", host, None, 200),
        ("/api/projects", host.upper(), f"https://{host}", 200),
        ("/api/projects", host, f"http://{host}", 403),
        ("/api/projects", host, "https://evil.example", 403),
        ("/api/projects", host, f"https://{host}.evil.example", 403),
        ("/api/projects", host, f"https://{host}:8443", 403),
        ("/api/projects", "localhost", f"https://{host}", 403),
        ("/api/projects", "localhost", "http://localhost", 200),
        ("/api/projects", "localhost", "https://localhost", 403),
        ("/", f"{host}.evil.example", None, 403),
        ("/", f"evil{host}", None, 403),
        ("/", f"evil.{host}", None, 403),
        ("/", "other.tailnet-xxxx.ts.net", None, 403),
        ("/", f"{host}:8443", None, 403),
    ]

    async def statuses(allowed_host):
        app = portal.Portal().app(TOKEN, allowed_host)
        async with TestClient(TestServer(app)) as client:
            async def status(path, name, origin, token=TOKEN):
                headers = {"Host": name, "Authorization": f"Bearer {token}"}
                if origin:
                    headers["Origin"] = origin
                return (await client.get(path, headers=headers)).status

            wrong_token = await status("/api/projects", host, f"https://{host}", "wrong")
            return [(*case[:3], await status(*case[:3])) for case in cases], wrong_token

    assert await statuses(host) == (cases, 401)
    # Off by default: only this machine's own names work.
    default = [(*case[:3], case[3] if case[1] == "localhost" else 403) for case in cases]
    assert await statuses(None) == (default, 403)


async def test_page_headers(client):
    response = await client.get("/")
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-cache"


def test_it_listens_on_loopback_only(monkeypatch, configure):
    served = {}
    monkeypatch.setattr(portal.web, "run_app", lambda app, **options: served.update(options))
    configure("server: {host: 0.0.0.0, port: 9999}")
    portal.serve(9999, "mymac.tailnet-xxxx.ts.net")
    assert served["host"] == "127.0.0.1" and served["handler_cancellation"]


def test_token_file_is_private():
    token = auth.ensure_token()
    path = auth.paths.token_file()
    assert path.stat().st_mode & 0o777 == 0o600
    assert auth.ensure_token() == token != auth.rotate_token()
    assert path.stat().st_mode & 0o777 == 0o600


ASK = {"session": "demo", "text": "demo asks", "tool": "Bash", "input": {"command": "ls"}, "wait": 20}


@pytest.fixture
def status(monkeypatch):
    """What Claude reports for session ``demo``; the test changes it."""
    now = {"status": "busy"}
    monkeypatch.setattr(portal.sessions, "listing", lambda: [{"name": "demo", **now}])
    return now


async def test_answering_a_prompt(client, status):
    async with client.ws_connect("/ws/events", protocols=WS) as ws:
        for behavior in ("allow", "deny"):
            asking = asyncio.create_task(client.post("/api/permissions", json=ASK))
            [prompt] = await until(ws, "prompts", len)
            assert prompt["input"] == {"command": "ls"}
            assert (await client.post(f"/api/permissions/{prompt['id']}", json={"behavior": "maybe"})).status == 400
            assert (await client.post(f"/api/permissions/{prompt['id']}", json={"behavior": behavior})).status == 200
            assert await (await asking).json() == {"behavior": behavior}
            await until(ws, "prompts", lambda prompts: not prompts)
        assert (await client.post("/api/permissions/1", json={"behavior": "allow"})).status == 400


async def test_a_prompt_nobody_answers_is_left_to_the_terminal(client, status):
    assert await (await client.post("/api/permissions", json=ASK)).json() == {"behavior": None}  # no browser
    async with client.ws_connect("/ws/events", protocols=WS):
        response = await client.post("/api/permissions", json={**ASK, "wait": 0.2})
        assert await response.json() == {"behavior": None}


async def test_a_prompt_answered_in_the_terminal_leaves_the_portal(client, status):
    async with client.ws_connect("/ws/events", protocols=WS) as ws:
        asking = asyncio.create_task(client.post("/api/permissions", json=ASK))
        await until(ws, "prompts", len)
        status["status"] = "waiting"
        await until(ws, "sessions", lambda rows: rows[0]["status"] == "waiting")
        assert not asking.done()
        status["status"] = "busy"
        assert await (await asyncio.wait_for(asking, 5)).json() == {"behavior": None}
        await until(ws, "prompts", lambda prompts: not prompts)


async def test_a_session_shows_when_its_voice_is_in_use(client, status, monkeypatch):
    monkeypatch.setattr(portal, "_MAX_VOICE_SECONDS", 0.3)
    async with client.ws_connect("/ws/events", protocols=WS) as ws:
        for state, shown in (("preparing", {"demo": "preparing"}), ("speaking", {"demo": "speaking"}), (None, {}),
                             ("speaking", {"demo": "speaking"})):
            assert (await client.post("/api/voice", json={"session": "demo", "state": state})).status == 200
            await until(ws, "voices", lambda voices: voices == shown)
        await until(ws, "voices", lambda voices: not voices)  # its process died
        assert (await client.post("/api/voice", json={"session": "demo", "state": "loud"})).status == 400


async def test_a_hook_that_hangs_up_takes_its_prompt_along(client, status):
    async with client.ws_connect("/ws/events", protocols=WS) as ws:
        async with aiohttp.ClientSession(headers=BEARER) as hook:
            with pytest.raises(asyncio.TimeoutError):
                await hook.post(client.make_url("/api/permissions"), json=ASK,
                                timeout=aiohttp.ClientTimeout(total=0.5))
        await until(ws, "prompts", len)
        await until(ws, "prompts", lambda prompts: not prompts)


async def test_start_type_and_stop_from_the_browser(client, fake_claude, project):
    async with client.ws_connect("/ws/events", protocols=WS) as events:
        bad = await client.post("/api/sessions", json={"project": "../secrets"})
        assert bad.status == 400 and "choose a project" in (await bad.json())["error"]
        started = await client.post("/api/sessions", json={"project": "demo", "posture": "", "name": "a/b"})
        [report] = [json.loads(f.read_text()) for f in fake_claude.glob("*.json")]
        assert report["argv"][report["argv"].index("--worktree") + 1] == "b"
        assert (await started.json())["posture"] == "auto"
        await until(events, "sessions", lambda rows: [r["name"] for r in rows] == ["a/b"])

        async with client.ws_connect("/ws/terminal/a/b?cols=100&rows=30", protocols=WS) as ws:
            screen = b""
            while "❯".encode() not in screen:
                screen += (await ws.receive(timeout=5)).data
            await ws.send_str('{"cols": 90, "rows": 20}')
            # A late "what terminal are you" reply must not be typed.
            await ws.send_bytes("\x1b[?1;2ctyped ünï".encode() + b"!" * 700 + b"\r")
            said = "heard: typed ünï" + "!" * 700
            for _ in range(50):
                await asyncio.sleep(0.1)
                text = await asyncio.to_thread(tmux.run, "capture-pane", "-pJ", "-S", "-100", "-t", "=a/b:")
                if said in text:
                    break
            assert said in text
            size = await asyncio.to_thread(tmux.run, "display-message", "-p", "-t", "=a/b:", "#{window_width}")
            assert size.strip() == "90"

            assert (await client.delete("/api/sessions/a/b")).status == 200
            while not ws.closed:
                await ws.receive(timeout=5)
            assert ws.close_code == 4404
        await until(events, "sessions", lambda rows: not rows)


async def test_closing_the_browser_leaves_the_session(client, fake_claude, project):
    await asyncio.to_thread(sessions.new, "demo")
    async with client.ws_connect("/ws/terminal/demo", protocols=WS) as ws:
        await ws.receive(timeout=5)
    await asyncio.sleep(0.3)
    assert tmux.exists("demo")
    assert not tmux.run("list-clients")


async def test_a_closing_terminal_does_not_hold_up_tmux(client, fake_claude, project):
    await asyncio.to_thread(sessions.new, "demo")
    async with client.ws_connect("/ws/terminal/demo", protocols=WS) as ws:
        await ws.receive(timeout=5)
    started = asyncio.get_running_loop().time()
    while await asyncio.to_thread(tmux.run, "list-clients"):
        await asyncio.sleep(0.01)
    assert asyncio.get_running_loop().time() - started < 0.4  # it was 0.6


async def test_the_portal_does_not_stop_itself(client):
    assert (await client.delete("/api/sessions/agentwire-portal")).status == 400
