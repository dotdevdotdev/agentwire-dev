"""Alerts on other devices: in the portal's page when it can play, else as a notification.

A page in the background may be frozen while its connection still looks fine. So
each page is first asked whether it can play, and only one that answers in time
gets the sound. A page that wakes up later finds nothing waiting for it.
"""

from __future__ import annotations

import asyncio
import itertools

from aiohttp import web

from . import push

_ANSWER_SECONDS = 2


class Devices:
    def __init__(self) -> None:
        #: Pages that want alerts -> their device. A device can have several.
        self.pages: dict[web.WebSocketResponse, str] = {}
        self.offers: dict[int, dict[str, asyncio.Future]] = {}
        self.ids = itertools.count(1)

    def heard(self, page: web.WebSocketResponse, message: dict) -> None:
        """A page turned alerts on or off, or can play what it was offered."""
        if "alerts" in message:
            if message["alerts"]:
                self.pages[page] = str(message["alerts"])
            else:
                self.pages.pop(page, None)
        elif answer := self.offers.get(message.get("ready"), {}).get(self.pages.get(page)):
            if not answer.done():  # the device's first page plays; its others stay quiet
                answer.set_result(page)

    async def _offer(self) -> dict[str, web.WebSocketResponse]:
        """The page of each device that can play right now."""
        offer = next(self.ids)
        loop = asyncio.get_running_loop()
        answers = self.offers[offer] = {device: loop.create_future() for device in self.pages.values()}
        if not answers:
            del self.offers[offer]
            return {}
        # Not awaited: a frozen page may not even take the question.
        asking = [asyncio.ensure_future(page.send_json({"offer": offer})) for page in self.pages]
        try:
            await asyncio.wait(answers.values(), timeout=_ANSWER_SECONDS)
        finally:
            del self.offers[offer]
            for task in asking:
                task.cancel()
            await asyncio.gather(*asking, return_exceptions=True)
        return {device: answer.result() for device, answer in answers.items() if answer.done()}

    async def alert(self, session: str, text: str, audio: str | None) -> dict[str, str]:
        """Device -> ``played``, ``notified`` or ``missed``. *audio* is a WAV in base64."""
        pages = await self._offer() if audio else {}

        async def reach(device: str) -> str:
            if page := pages.get(device):
                try:
                    await page.send_json({"alert": {"session": session, "text": text, "audio": audio}})
                    return "played"
                except ConnectionError:
                    pass
            return "notified" if await push.send(device, {"session": session, "text": text}) else "missed"

        everyone = sorted({*self.pages.values(), *pages, *push.devices()})
        return dict(zip(everyone, await asyncio.gather(*map(reach, everyone))))
