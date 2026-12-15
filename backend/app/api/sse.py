"""SSE hub: one queue per investigation, replay-safe.

A dropped browser tab never kills a run; a reconnecting client gets the events
that are still buffered and the terminal `done` event.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any


class Hub:
    def __init__(self) -> None:
        self._queues: dict[str, list[asyncio.Queue]] = {}
        self._buffers: dict[str, list[dict[str, Any]]] = {}
        self._finished: set[str] = set()

    def create(self, inv_id: str) -> None:
        self._queues[inv_id] = []
        self._buffers[inv_id] = []

    def subscribe(self, inv_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self._queues.setdefault(inv_id, []).append(queue)
        for event in self._buffers.get(inv_id, []):
            queue.put_nowait(event)
        if inv_id in self._finished:
            queue.put_nowait({"event": "done", "data": {"status": "finished", "replay": True}})
        return queue

    def unsubscribe(self, inv_id: str, queue: asyncio.Queue) -> None:
        if inv_id in self._queues and queue in self._queues[inv_id]:
            self._queues[inv_id].remove(queue)

    async def publish(self, inv_id: str, event: str, data: dict[str, Any]) -> None:
        payload = {"event": event, "data": data}
        self._buffers.setdefault(inv_id, []).append(payload)
        if event == "done":
            self._finished.add(inv_id)
        for queue in list(self._queues.get(inv_id, [])):
            await queue.put(payload)

    def is_finished(self, inv_id: str) -> bool:
        return inv_id in self._finished


def encode(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


hub = Hub()
