"""LightsController: runs the scene engine and pushes scenes to the adapters.

With no bridge configured it still runs. Scene changes are logged to the HUD so
you can see exactly what the room would do.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from typing import Any, Awaitable, Callable

from ..config import Settings
from .homeassistant import HomeAssistantAdapter
from .hue import HueAdapter
from .scenes import SCENES, SceneEngine

log = logging.getLogger("overwatch.lights")
Notify = Callable[[str, dict[str, Any]], Awaitable[None]]


class LightsController:
    def __init__(self, settings: Settings, notify: Notify | None = None):
        self.settings = settings
        self.engine = SceneEngine()
        self.adapters: list[Any] = []
        self.log: deque[dict[str, Any]] = deque(maxlen=40)
        self._notify = notify
        self._cycle: asyncio.Task[None] | None = None
        self.configure()

    def configure(self) -> None:
        """(Re)build adapters from settings. Called at start and after pairing."""
        old, self.adapters = self.adapters, []
        for adapter in old:
            asyncio.ensure_future(adapter.close())
        s = self.settings
        if s.hue_bridge_ip and s.hue_app_key:
            self.adapters.append(HueAdapter(s.hue_bridge_ip, s.hue_app_key, s.hue_group_id))
        if s.ha_url and (s.ha_token or s.ha_webhook_id):
            self.adapters.append(HomeAssistantAdapter(s.ha_url, s.ha_token, s.ha_scene_prefix, s.ha_webhook_id))

    @property
    def hue(self) -> HueAdapter | None:
        return next((a for a in self.adapters if isinstance(a, HueAdapter)), None)

    # ------------------------------------------------------------------ tick
    async def update(self, feed_alive: bool, paused: bool, wanted_level: int) -> None:
        scene = self.engine.update(time.monotonic(), feed_alive, paused, wanted_level)
        if scene:
            await self._show(scene, reason=f"wanted {wanted_level}" if "wanted" in scene else scene.replace("_", " "))

    async def flash(self, scene: str) -> None:
        shown = self.engine.flash(scene, time.monotonic())
        if shown:
            await self._show(shown, reason="event")

    async def set_manual(self, scene: str | None) -> dict[str, Any]:
        self.engine.set_manual(scene, time.monotonic())
        if scene and scene != "auto" and not self.engine.frozen and self.engine.enabled:
            self.engine.current = scene
            await self._show(scene, reason="manual")
        return self.status()

    async def set_enabled(self, enabled: bool) -> None:
        self.engine.enabled = enabled

    async def set_frozen(self, frozen: bool) -> None:
        self.engine.frozen = frozen
        if frozen:
            self._stop_cycle()  # hold whatever color the room is on right now

    # ------------------------------------------------------------- applying
    def _stop_cycle(self) -> None:
        if self._cycle and not self._cycle.done():
            self._cycle.cancel()
        self._cycle = None

    async def _show(self, scene_name: str, reason: str = "") -> None:
        spec = SCENES[scene_name]
        self._stop_cycle()
        entry = {
            "at": time.time(),
            "scene": scene_name,
            "label": spec.label,
            "reason": reason,
            "delivered": [a.name for a in self.adapters] or ["log only"],
        }
        self.log.appendleft(entry)
        log.info("Lights -> %s (%s)", scene_name, reason)
        if self._notify:
            await self._notify("lights", {**self.status(), "event": entry})
        self._cycle = asyncio.create_task(self._run_scene(scene_name))

    async def _run_scene(self, scene_name: str) -> None:
        spec = SCENES[scene_name]
        try:
            if spec.restore:
                await asyncio.gather(*(a.restore() for a in self.adapters), return_exceptions=True)
                return
            step = 0
            while True:
                state = spec.steps[step % len(spec.steps)]
                calls = []
                for adapter in self.adapters:
                    if hasattr(adapter, "apply_scene"):
                        calls.append(adapter.apply_scene(scene_name, step))
                    else:
                        calls.append(adapter.apply(state))
                await asyncio.gather(*calls, return_exceptions=True)
                if len(spec.steps) == 1 or spec.step_seconds <= 0:
                    return
                step += 1
                await asyncio.sleep(spec.step_seconds)
        except asyncio.CancelledError:
            pass

    async def close(self) -> None:
        self._stop_cycle()
        for adapter in self.adapters:
            await adapter.close()

    def status(self) -> dict[str, Any]:
        return {
            **self.engine.status(),
            "adapters": [a.status() for a in self.adapters],
            "configured": bool(self.adapters),
            "log": list(self.log)[:12],
        }
