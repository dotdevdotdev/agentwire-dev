"""One browser terminal: a ``tmux attach`` in a PTY, piped over a WebSocket.

Binary frames are terminal bytes both ways. The browser's only text frame is
``{"cols": n, "rows": n}``.
"""

from __future__ import annotations

import asyncio
import fcntl
import json
import os
import pty
import re
import signal
import struct
import termios

from aiohttp import WSMsgType, web

#: xterm.js answers tmux's "what terminal are you" query; late answers would
#: land in the session as typed text.
_DEVICE_REPLY = re.compile(rb"\x1b\[[?>]?[0-9;]*c")
#: tmux drops input that arrives faster than this, which cut long pastes short.
_CHUNK, _CHUNK_PAUSE = 512, 0.01
_MAX_QUEUED = 256


def _set_size(fd: int, cols: int, rows: int) -> None:
    clamp = lambda n: max(2, min(int(n), 1000))  # noqa: E731
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", clamp(rows), clamp(cols), 0, 0))


async def _write(fd: int, data: bytes) -> None:
    while data:
        try:
            data = data[os.write(fd, data[:_CHUNK]):]
        except BlockingIOError:
            pass
        if data:
            await asyncio.sleep(_CHUNK_PAUSE)


async def bridge(ws: web.WebSocketResponse, session: str, cols: int, rows: int) -> None:
    """Pipe *ws* to *session* until either side closes. The session is unaffected."""
    loop = asyncio.get_running_loop()
    master, slave = pty.openpty()
    _set_size(slave, cols, rows)
    environment = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    try:
        process = await asyncio.create_subprocess_exec(
            "tmux", "-u", "attach-session", "-t", f"={session}",
            stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
            env={**environment, "TERM": "xterm-256color", "COLORTERM": "truecolor"},
        )
    except BaseException:
        os.close(master)
        raise
    finally:
        os.close(slave)
    os.set_blocking(master, False)

    output: asyncio.Queue[bytes] = asyncio.Queue()

    def readable() -> None:
        try:
            data = os.read(master, 65536)
        except BlockingIOError:
            return
        except OSError:  # Linux reports a closed PTY this way
            data = b""
        output.put_nowait(data)
        if not data or output.qsize() > _MAX_QUEUED:
            loop.remove_reader(master)

    async def to_browser() -> None:
        while data := await output.get():
            await ws.send_bytes(data)
            if output.empty():
                loop.add_reader(master, readable)

    async def from_browser() -> None:
        async for message in ws:
            if message.type == WSMsgType.BINARY:
                await _write(master, _DEVICE_REPLY.sub(b"", message.data))
            elif message.type == WSMsgType.TEXT:
                size = json.loads(message.data)
                _set_size(master, size["cols"], size["rows"])
                if process.returncode is None:
                    process.send_signal(signal.SIGWINCH)

    loop.add_reader(master, readable)
    tasks = [asyncio.create_task(to_browser()), asyncio.create_task(from_browser())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        loop.remove_reader(master)
        # Hang up before anything else: a client that still has a terminal waits
        # over half a second for it to be read, and holds up all of tmux meanwhile.
        os.close(master)
        if process.returncode is None:
            process.terminate()
        await process.wait()
