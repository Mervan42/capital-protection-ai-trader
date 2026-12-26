"""Verteiler für WebSocket-Ereignisse. publish() ist aus jedem Thread aufrufbar."""

import asyncio
from typing import Any


class Bus:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queues: set[asyncio.Queue] = set()

    def attach(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._queues.discard(q)

    def _fanout(self, msg: dict) -> None:
        for q in list(self._queues):
            if q.full():
                q.get_nowait()  # langsame Clients verlieren das älteste Ereignis, nie das neueste
            q.put_nowait(msg)

    def publish(self, topic: str, data: Any) -> None:
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._fanout, {"topic": topic, "data": data})


bus = Bus()
