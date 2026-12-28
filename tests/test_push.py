"""Alerts on other devices: Web Push itself, and choosing between sound and notification."""

import asyncio
import base64
import json

import jwt
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from cryptography.hazmat.primitives.asymmetric import ec
from test_portal import WS, client, until  # noqa: F401

from agentwire import auth, devices, paths, push
from agentwire.errors import AgentwireError

#: The example of RFC 8291, section 5.
KEYS = {"p256dh": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        "auth": "BTBZMqHH6r4Tts7J_aSIgg"}
SENDER = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
SALT = "DGv6ra1nlYgDCS1FRnbzlw"
ENCRYPTED = ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tlz"
             "AC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")
SUBSCRIPTION = {"endpoint": "https://push.example/secret-address", "keys": KEYS}


def test_encryption_matches_the_standard():
    sender = ec.derive_private_key(int.from_bytes(push._decode(SENDER), "big"), ec.SECP256R1())
    message = push.encrypt(b"When I grow up, I want to be a watermelon", KEYS, sender, push._decode(SALT))
    assert push._encode(message) == ENCRYPTED


def test_devices_are_kept_privately_until_the_token_changes():
    push.subscribe("tablet", SUBSCRIPTION)
    assert push.devices() == {"tablet"}
    assert paths.push_file().stat().st_mode & 0o777 == 0o600
    auth.rotate_token()
    assert push.devices() == set()


def test_only_real_subscriptions_are_kept():
    bad = [{}, {"endpoint": "https://x"}, {**SUBSCRIPTION, "endpoint": "http://x"}, {**SUBSCRIPTION, "endpoint": 1},
           {**SUBSCRIPTION, "keys": {**KEYS, "p256dh": "AAAA"}}]
    for subscription in bad:
        with pytest.raises(AgentwireError):
            push.subscribe("tablet", subscription)
    assert push.devices() == set()


async def test_sending(caplog):
    got = []
    status = 201

    async def receive(request):
        got.append((request.headers, await request.read()))
        return web.Response(status=status)

    app = web.Application()
    app.router.add_post("/{address}", receive)
    async with TestServer(app) as service:
        push.subscribe("tablet", SUBSCRIPTION)
        state = push._load()
        state["devices"]["tablet"]["endpoint"] = str(service.make_url("/secret-address"))
        push._save(state)
        assert await push.send("tablet", {"text": "hi"})
        [(headers, body)] = got
        assert headers["Content-Encoding"] == "aes128gcm" and headers["Urgency"] == "high" and b"hi" not in body
        token, key = (part.split("=", 1)[1] for part in headers["Authorization"].removeprefix("vapid ").split(", "))
        assert key == push.public_key()
        public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push._decode(key))
        claims = jwt.decode(token, public, ["ES256"], audience=str(service.make_url("")).rstrip("/"))
        assert "@" not in claims["sub"]

        for status, kept in ((500, {"tablet"}), (410, set())):
            assert not await push.send("tablet", {"text": "hi"})
            assert push.devices() == kept
        assert not await push.send("tablet", {"text": "hi"}) and len(got) == 3
    assert "answered 500" in caplog.text and "secret-address" not in caplog.text


@pytest.fixture
def pushed(monkeypatch):
    sent = []

    async def send(device, message):
        sent.append((device, message["text"]))
        return True

    monkeypatch.setattr(push, "send", send)
    monkeypatch.setattr(devices, "_ANSWER_SECONDS", 0.3)
    return sent


ALERT = {"session": "demo", "text": "demo is waiting for you.", "audio": base64.b64encode(b"wav").decode()}


async def page(client, device):  # noqa: F811
    ws = await client.ws_connect("/ws/events", protocols=WS)
    await ws.receive_json()
    await ws.send_json({"alerts": device})
    return ws


async def alert(client, body=ALERT):  # noqa: F811
    response = await client.post("/api/alerts", json=body)
    assert response.status == 200
    return await response.json()


async def test_a_page_that_can_play_gets_the_sound_once_per_device(client, pushed):  # noqa: F811
    assert (await client.put("/api/push/tablet", json=SUBSCRIPTION)).status == 200
    tabs = [await page(client, "tablet"), await page(client, "tablet")]
    other = await client.ws_connect("/ws/events", protocols=WS)  # never turned alerts on
    asking = asyncio.create_task(alert(client))
    for tab in tabs:
        await tab.send_json({"ready": await until(tab, "offer", bool)})
    assert await asking == {"tablet": "played"} and pushed == []
    assert await until(tabs[0], "alert", bool) == ALERT
    for quiet in (tabs[1], other):
        with pytest.raises(asyncio.TimeoutError):
            while "alert" not in await quiet.receive_json(timeout=0.3):
                pass


async def test_a_page_that_cannot_play_is_notified_and_not_played_later(client, pushed):  # noqa: F811
    await client.put("/api/push/tablet", json=SUBSCRIPTION)
    frozen = await page(client, "tablet")
    assert await alert(client) == {"tablet": "notified"}
    assert pushed == [("tablet", ALERT["text"])]
    await frozen.send_json({"ready": await until(frozen, "offer", bool)})  # it wakes up too late
    with pytest.raises(asyncio.TimeoutError):
        while "alert" not in await frozen.receive_json(timeout=0.3):
            pass

    await frozen.close()
    assert await alert(client) == {"tablet": "notified"}  # no page at all
    assert await alert(client, {**ALERT, "audio": None}) == {"tablet": "notified"}  # no voice
    await client.delete("/api/push/tablet")
    assert await alert(client) == {}


async def test_turning_alerts_off_in_the_page(client, pushed):  # noqa: F811
    tab = await page(client, "tablet")
    await tab.send_json({"alerts": None})
    await asyncio.sleep(0.1)
    assert await alert(client) == {}


async def test_who_may_use_the_routes(client):  # noqa: F811
    anonymous = {"Authorization": ""}
    for method, path in (("POST", "/api/alerts"), ("GET", "/api/push"), ("PUT", "/api/push/x"), ("DELETE", "/api/push/x")):
        assert (await client.request(method, path, headers=anonymous)).status == 401
    # Half a minute of speech is more than aiohttp takes by default.
    assert await alert(client, {**ALERT, "audio": "A" * (2 << 20)}) == {}
    assert (await client.get("/static/sw.js")).status == 200
    assert "PRIVATE" not in json.dumps(await (await client.get("/api/push")).json())
