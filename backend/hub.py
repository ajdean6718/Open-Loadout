"""WebSocket hub: fan-out of live events and handler audio to every open HUD."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket

log = logging.getLogger("overwatch.hub")


class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.audio_clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    async def broadcast(self, kind: str, data: Any) -> None:
        if not self.clients:
            return
        message = json.dumps({"type": kind, "data": data}, default=str)
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(message)
            except Exception:  # noqa: BLE001 - a closed tab must not break the others
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    def publish(self, kind: str, data: Any) -> None:
        """Thread-safe broadcast for code running outside the event loop."""
        if self.loop is not None and not self.loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.broadcast(kind, data), self.loop)

    async def send_audio(self, pcm: bytes) -> None:
        dead = []
        for ws in list(self.audio_clients):
            try:
                await ws.send_bytes(pcm)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.audio_clients.discard(ws)

    async def send_audio_control(self, message: dict[str, Any]) -> None:
        text = json.dumps(message)
        for ws in list(self.audio_clients):
            try:
                await ws.send_text(text)
            except Exception:  # noqa: BLE001
                self.audio_clients.discard(ws)
