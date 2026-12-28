"""Turn text into sound: ask the voice server for WAV, play it on this machine."""

from __future__ import annotations

import asyncio
import logging
import sys
import tempfile
from collections.abc import Awaitable, Callable

import aiohttp

from .config import TTS
from .playback_lane import Lane

logger = logging.getLogger(__name__)

#: Called with ``preparing``, ``speaking``, then None.
Report = Callable[[str | None], Awaitable[None]]
#: Called with the text and its WAV, if there is one.
Share = Callable[[str, bytes | None], Awaitable[None]]

_PLAYERS = {"darwin": (["/usr/bin/afplay"],)}.get(sys.platform, (["paplay"], ["aplay", "-q"], ["play", "-q"]))
#: Absolute on macOS: people shadow `say` on PATH with an `agentwire say` wrapper.
_SYSTEM_VOICE = "/usr/bin/say" if sys.platform == "darwin" else "espeak"


async def synthesize(tts: TTS, text: str) -> bytes | None:
    """WAV of *text*, or None when the voice server is down or still loading."""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as http:
            async with http.post(f"{tts.base_url}/tts", json={"text": text, "voice": tts.voice}) as r:
                if r.status == 200:
                    return await r.read()
                logger.warning("voice server answered %s", r.status)
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        logger.warning("voice server unavailable: %s", type(e).__name__)
    return None


async def _run(*command: str) -> bool:
    try:
        process = await asyncio.create_subprocess_exec(
            *command, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
    except FileNotFoundError:
        return False
    return await process.wait() == 0


async def _unreported(_: str | None) -> None:
    pass


async def play(audio: bytes | None, text: str, report: Report = _unreported) -> bool:
    """Play on this machine's speakers, after anything already playing.

    Without *audio* the operating system's own voice speaks *text*.
    """
    async with Lane().aturn(text) as my_turn:
        if not my_turn:
            return False
        await report("speaking")
        if audio is None:
            return await _run(_SYSTEM_VOICE, "--", text)
        with tempfile.NamedTemporaryFile(suffix=".wav") as f:
            f.write(audio)
            f.flush()
            for player in _PLAYERS:
                if await _run(*player, f.name):
                    return True
    return False


async def say(tts: TTS, text: str, report: Report = _unreported, *,
              speaker: bool = True, share: Share | None = None) -> bool:
    """Speak *text* here, and at the same time hand the sound to *share*."""
    await report("preparing")
    try:
        audio = await synthesize(tts, text)
        jobs = [play(audio, text, report)] if speaker else []
        if share:
            jobs.append(share(text, audio))
        results = await asyncio.gather(*jobs)
        return results[0] if speaker else True
    finally:
        await report(None)
