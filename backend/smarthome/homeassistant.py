"""Optional Home Assistant adapter.

Two ways to drive it, both using HA_URL:
- Scenes (needs HA_TOKEN): calls scene.turn_on for `<HA_SCENE_PREFIX><scene name>`,
  for example scene.overwatch_wanted_chase. Create those scenes in Home Assistant.
- Webhook (HA_WEBHOOK_ID): posts {"scene": ..., "step": ...} to an automation,
  which can then do anything you like.
"""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from .scenes import LightState

TIMEOUT = aiohttp.ClientTimeout(total=5)


class HomeAssistantAdapter:
    name = "home_assistant"

    def __init__(self, url: str, token: str | None = None, scene_prefix: str = "scene.overwatch_", webhook_id: str | None = None):
        self.url = url.rstrip("/")
        self.token, self.scene_prefix, self.webhook_id = token, scene_prefix, webhook_id
        self._session: aiohttp.ClientSession | None = None
        self._last_scene: str | None = None
        self.error: str | None = None

    async def _post(self, path: str, body: dict[str, Any]) -> None:
        if self._session is None or self._session.closed:
            headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
            self._session = aiohttp.ClientSession(timeout=TIMEOUT, headers=headers)
        try:
            async with self._session.post(f"{self.url}{path}", json=body) as response:
                self.error = None if response.status < 400 else f"Home Assistant answered {response.status}"
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            self.error = str(exc)

    async def apply_scene(self, scene: str, step: int = 0) -> None:
        """Scene-level hook. Home Assistant handles its own pulsing, so steps past the first are skipped."""
        if self.webhook_id:
            await self._post(f"/api/webhook/{self.webhook_id}", {"scene": scene, "step": step})
            return
        if step == 0 or scene != self._last_scene:
            self._last_scene = scene
            await self._post("/api/services/scene/turn_on", {"entity_id": f"{self.scene_prefix}{scene}"})

    async def apply(self, state: LightState) -> None:  # per-step color control is left to Home Assistant
        return None

    async def restore(self) -> None:
        await self.apply_scene("idle")

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    def status(self) -> dict[str, Any]:
        mode = "webhook" if self.webhook_id else "scenes"
        return {"adapter": self.name, "connected": self.error is None, "url": self.url, "mode": mode, "error": self.error}
