"""Config, installer, services, voice and the command line."""

import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from agentwire import __main__ as cli
from agentwire import (
    client,
    config,
    doctor,
    installer,
    mcp_server,
    paths,
    services,
    sessions,
    speech,
)
from agentwire.errors import AgentwireError
from agentwire.tts import server as tts_server


def test_config_defaults_and_overrides(configure):
    assert config.load().session.default_posture == "auto"
    assert config.load().server.allowed_host is None
    configure("server: {port: 9, host: 0.0.0.0}\nscheduler: {autostart: true}\ntts:\n")
    loaded = config.load()
    assert loaded.server.port == 9
    assert loaded.unknown == ["server.host", "scheduler"]
    configure("server: {allowed_host: MyMac.tailnet-xxxx.ts.net}")
    assert config.load().server.allowed_host == "mymac.tailnet-xxxx.ts.net"


@pytest.mark.parametrize("text, problem", [
    ("session: {default_posture: bypass}", "default_posture must be one of auto, prompted"),
    ("server: {port: high}", "server.port must be a whole number"),
    ("tts: {enabled: 1}", "tts.enabled must be true or false"),
    ("tts: 5", "tts must be a mapping"),
    *((f"server: {{allowed_host: '{host}'}}", "server.allowed_host must be one full hostname") for host in (
        "", "*", "*.ts.net", ".ts.net", "mymac", "https://a.ts.net", "a.ts.net:443", "a.ts.net/",
        "a.ts.net,b.ts.net", "100.64.0.1", "a.ts.net\\n")),
    ("a: [", "cannot read"),
])
def test_config_mistakes_are_reported(configure, text, problem):
    configure(text)
    with pytest.raises(AgentwireError, match=problem):
        config.load()


def test_install_is_repeatable_and_leaves_the_rest_alone(isolated):
    settings = isolated / ".claude" / "settings.json"
    settings.parent.mkdir()
    mine = {"model": "x", "permissions": {"allow": ["Bash(ls)"]},
            "hooks": {"Notification": [{"hooks": [{"type": "command", "command": "mine"}]}],
                      "PreToolUse": []}}
    settings.write_text(json.dumps(mine))
    assert installer.problems()

    installer.install()
    installed = json.loads(settings.read_text())
    assert installed["permissions"] == mine["permissions"]  # no pre-approved commands
    assert installed["hooks"]["Notification"][0] == mine["hooks"]["Notification"][0]
    [request] = installed["hooks"]["PermissionRequest"]
    assert request["hooks"][0]["command"] == "agentwire hook"
    assert request["hooks"][0]["timeout"] > config.load().alerts.permission_wait
    assert not installer.problems()

    installer.install()
    assert json.loads(settings.read_text()) == installed
    skill = isolated / ".claude/skills/brainstorm/SKILL.md"
    assert skill.exists()

    installer.uninstall()
    assert json.loads(settings.read_text()) == mine
    assert not skill.parent.exists()


def test_a_skill_of_your_own_is_kept(isolated):
    skill = isolated / ".claude/skills/brainstorm/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("mine")
    installer.install()
    installer.uninstall()
    assert skill.read_text() == "mine"


def test_services_run_this_install_wherever_they_are_started(tmp_path, monkeypatch):
    """``python -m agentwire`` would import a checkout in the current folder."""
    decoy = tmp_path / "agentwire"
    decoy.mkdir()
    (decoy / "__init__.py").write_text("raise SystemExit('wrong code')")
    monkeypatch.chdir(tmp_path)
    home = tmp_path / "elsewhere"
    home.mkdir()
    (home / "config.yaml").write_text("server: {port: 18799}\ntts: {enabled: false}")
    monkeypatch.setenv("AGENTWIRE_HOME", str(home))

    assert services.start("agentwire-portal", "portal", "serve")
    url = client.portal_url(config.load())
    assert services.wait_healthy(url)
    assert client.post(config.load(), "/api/permissions", {"wait": 0}).json() == {"behavior": None}
    assert services.stop("agentwire-portal")
    assert not services.healthy(url)
    assert client.post(config.load(), "/api/permissions", {}) is None


async def test_voice_server(monkeypatch):
    class Voice:
        def wav(self, text, voice):
            return f"{voice}:{text}".encode()

    monkeypatch.setattr(tts_server, "Kokoro", Voice)
    async with TestClient(TestServer(tts_server.create_app())) as http:
        assert (await http.post("/tts", json={"text": " "})).status == 400
        assert await (await http.get("/health")).json() == {"status": "ok"}
        tts = config.TTS(url=str(http.make_url("/")), voice="af_sky")
        assert await speech.synthesize(tts, "hi") == b"af_sky:hi"


async def test_speech_falls_back_to_the_system_voice(monkeypatch):
    played = []

    async def run(*command):
        played.append(command)
        return True

    monkeypatch.setattr(speech, "_run", run)
    async def report(state):
        played.append(state)

    assert await speech.say(config.TTS(url="http://127.0.0.1:9"), "-v hello", report)
    assert played == ["preparing", "speaking", (speech._SYSTEM_VOICE, "--", "-v hello"), None]


def test_command_line(monkeypatch, capsys, fake_claude, project):
    def run(*args):
        monkeypatch.setattr("sys.argv", ["agentwire", *args])
        code = cli.main()
        return code, capsys.readouterr()

    code, out = run("new", "-s", "demo", "-p", str(project), "--posture", "auto", "--first-message", "hi", "--json")
    assert code == 0 and json.loads(out.out)["session"] == "demo"
    code, out = run("list", "--sessions")
    assert "demo" in out.out and "idle" in out.out
    assert run("send", "-s", "demo", "two", "words")[0] == 0
    code, out = run("output", "-s", "demo", "-n", "20")
    assert "heard:" in out.out
    assert run("send", "-s", "demo")[0] == 1
    assert run("kill", "-s", "demo")[0] == 0
    code, out = run("kill", "-s", "demo", "--json")
    assert code == 1 and json.loads(out.out)["success"] is False
    with pytest.raises(SystemExit):
        run("new", "-s", "demo", "--posture", "bypass")


def test_doctor(monkeypatch, fake_claude, configure):
    configure("channels: {}")
    monkeypatch.setattr(doctor.tmux_socket, "find_orphaned_servers", lambda: [])
    paths.config_file().chmod(0o644)
    failed = [what for ok, what, _ in doctor.checks() if not ok]
    assert [w for w in failed if "readable only by you" in w]
    assert "the config has no unknown keys" in failed and "hooks and skills are installed" in failed
    assert "tmux is installed" not in failed


def test_every_way_in_names_worktrees_alike(monkeypatch, fake_claude, project):
    """project/branch means a worktree from the command line and MCP (the portal: test_portal)."""
    called = []
    monkeypatch.setattr(sessions, "new", lambda name, **options: called.append((name, options["base"])) or {
        "session": name, "path": "", "state": "ready"})
    monkeypatch.setattr("sys.argv", ["agentwire", "new", "-s", "demo/fix", "--base", "main"])
    assert cli.main() == 0
    mcp_server.session_create("demo/fix", base="main")
    assert called == [("demo/fix", "main")] * 2


async def test_mcp_tools():
    names = {tool.name for tool in await mcp_server.server.list_tools()}
    assert names == {"session_create", "sessions_list", "session_output", "session_send",
                     "session_kill", "say"}




async def test_an_alert_goes_to_devices_with_or_without_the_speaker(monkeypatch):
    played, shared = [], []

    async def synthesize(tts, text):
        return b"wav"

    async def play(audio, text, report):
        played.append(audio)
        return True

    async def share(text, audio):
        shared.append((text, audio))

    monkeypatch.setattr(speech, "synthesize", synthesize)
    monkeypatch.setattr(speech, "play", play)
    assert await speech.say(config.TTS(), "hi", share=share)
    assert await speech.say(config.TTS(), "hi", share=share, speaker=False)
    assert played == [b"wav"] and shared == [("hi", b"wav")] * 2
    assert await speech.say(config.TTS(), "hi")  # a plain `agentwire say` stays here
    assert len(played) == 2 and len(shared) == 2
