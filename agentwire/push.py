"""Web Push: reach a device whose browser has put the portal's page to sleep.

The message goes through the browser maker's push service, which only passes it
on: it is encrypted for that one browser (RFC 8291) and signed with this
machine's own key (VAPID, RFC 8292). A subscription's address is enough to
reach the device, so addresses are kept like the token and never logged.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import time
from urllib.parse import urlsplit

import aiohttp
import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import paths
from .errors import AgentwireError

logger = logging.getLogger(__name__)

#: Who runs this sender, which VAPID asks for. The project, never the user.
_CONTACT = "https://github.com/dotdevdotdev/agentwire-dev"
#: Seconds the push service keeps an alert for a device it cannot reach.
_TTL = 600
_RECORD_SIZE = 4096


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _derive(salt: bytes, secret: bytes, info: bytes, length: int) -> bytes:
    return HKDF(hashes.SHA256(), length, salt, info).derive(secret)


def encrypt(message: bytes, keys: dict, sender: ec.EllipticCurvePrivateKey, salt: bytes) -> bytes:
    """*message* as one aes128gcm record that only the subscribed browser can read."""
    theirs, ours = _decode(keys["p256dh"]), _point(sender.public_key())
    shared = sender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    secret = _derive(_decode(keys["auth"]), shared, b"WebPush: info\0" + theirs + ours, 32)
    key = _derive(salt, secret, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _derive(salt, secret, b"Content-Encoding: nonce\0", 12)
    header = salt + _RECORD_SIZE.to_bytes(4, "big") + bytes([len(ours)]) + ours
    return header + AESGCM(key).encrypt(nonce, message + b"\x02", None)


# --- the key and the devices, in one private file ------------------------------


def _load() -> dict:
    try:
        return json.loads(paths.push_file().read_text())
    except FileNotFoundError:
        key = ec.generate_private_key(ec.SECP256R1()).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        state = {"key": key.decode(), "devices": {}}
        _save(state)
        return state


def _save(state: dict) -> None:
    paths.write_private(paths.push_file(), json.dumps(state))


def _public_key(state: dict) -> str:
    key = serialization.load_pem_private_key(state["key"].encode(), None)
    return _encode(_point(key.public_key()))


def public_key() -> str:
    return _public_key(_load())


def devices() -> set[str]:
    return set(_load()["devices"])


def subscribe(device: str, subscription: object) -> None:
    try:
        endpoint, keys = subscription["endpoint"], subscription["keys"]
        if urlsplit(endpoint).scheme != "https":
            raise ValueError
        kept = {"endpoint": endpoint, "keys": {k: str(keys[k]) for k in ("p256dh", "auth")}}
        encrypt(b"", kept["keys"], ec.generate_private_key(ec.SECP256R1()), bytes(16))
    except (AttributeError, KeyError, TypeError, ValueError):
        raise AgentwireError("that is not a push subscription") from None
    state = _load()
    state["devices"][device] = kept
    _save(state)


def unsubscribe(device: str) -> None:
    state = _load()
    if state["devices"].pop(device, None):
        _save(state)


# --- sending ---------------------------------------------------------------------


async def send(device: str, message: dict) -> bool:
    """Whether the push service took it. A device that unsubscribed is forgotten."""
    state = _load()
    subscription = state["devices"].get(device)
    if subscription is None:
        return False
    endpoint = subscription["endpoint"]
    address = urlsplit(endpoint)
    signature = jwt.encode({"aud": f"{address.scheme}://{address.netloc}", "sub": _CONTACT,
                            "exp": int(time.time()) + 3600}, state["key"], algorithm="ES256")
    body = encrypt(json.dumps(message).encode(), subscription["keys"],
                   ec.generate_private_key(ec.SECP256R1()), os.urandom(16))
    headers = {"Authorization": f"vapid t={signature}, k={_public_key(state)}",
               "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
               "TTL": str(_TTL), "Urgency": "high"}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as http:
            async with http.post(endpoint, data=body, headers=headers, allow_redirects=False) as r:
                status = r.status
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        logger.warning("push service unreachable: %s", type(e).__name__)
        return False
    if status in (404, 410):
        unsubscribe(device)
    if status >= 300:
        logger.warning("push service answered %s", status)
    return status < 300
