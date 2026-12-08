"""Room lighting scenes and the engine that decides which one should be showing.

The engine is a pure function of (time, game state): no network, no sleeping.
That keeps it testable and makes the anti-flicker rules easy to read:
- a scene must be wanted for a short dwell time before the room switches to it
- leaving a chase takes longer than entering one, because stars blink
- the room never changes scene twice inside the cooldown window
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LightState:
    """One state for the whole room."""

    on: bool = True
    brightness: float = 50.0             # percent
    rgb: tuple[int, int, int] = (255, 180, 120)
    transition_ms: int = 800


@dataclass(frozen=True)
class SceneSpec:
    name: str
    label: str
    steps: tuple[LightState, ...]        # one step = steady, several = slow cycle
    step_seconds: float = 0.0
    restore: bool = False                # hand the room back to how we found it


SCENES: dict[str, SceneSpec] = {
    "night_cruise": SceneSpec(
        "night_cruise", "Night cruise",
        (LightState(brightness=22, rgb=(255, 96, 72), transition_ms=2500),),
    ),
    "wanted_chase": SceneSpec(
        "wanted_chase", "Wanted",
        (
            LightState(brightness=16, rgb=(255, 28, 28), transition_ms=900),
            LightState(brightness=16, rgb=(36, 60, 255), transition_ms=900),
        ),
        step_seconds=1.5,
    ),
    "wanted_chase_high": SceneSpec(
        "wanted_chase_high", "Wanted 4+",
        (
            LightState(brightness=26, rgb=(255, 20, 20), transition_ms=500),
            LightState(brightness=26, rgb=(30, 50, 255), transition_ms=500),
        ),
        step_seconds=0.9,
    ),
    "pause_menu": SceneSpec(
        "pause_menu", "Paused",
        (LightState(brightness=58, rgb=(255, 214, 170), transition_ms=1500),),
    ),
    "mission_passed": SceneSpec(
        "mission_passed", "Mission passed",
        (LightState(brightness=40, rgb=(40, 220, 130), transition_ms=400),),
    ),
    "idle": SceneSpec("idle", "Idle", (LightState(),), restore=True),
}
MANUAL_SCENES = ("night_cruise", "wanted_chase", "pause_menu", "mission_passed", "idle")

# How long a scene must be continuously wanted before the room switches to it.
ENTER_DWELL = {
    "wanted_chase": 0.8,
    "wanted_chase_high": 0.8,
    "pause_menu": 0.6,
    "night_cruise": 1.0,
    "idle": 10.0,
}
# Extra patience before leaving these scenes.
EXIT_DWELL = {"wanted_chase": 4.0, "wanted_chase_high": 4.0, "pause_menu": 0.6}
COOLDOWN = 2.0
FLASH_SECONDS = 2.5
MANUAL_HOLD_SECONDS = 15 * 60


class SceneEngine:
    def __init__(self) -> None:
        self.current: str | None = None      # scene the room is showing
        self.enabled = True                  # Lights Sync toggle
        self.frozen = False                  # Master Mute / Freeze Lights
        self._candidate: str | None = None
        self._candidate_since = 0.0
        self._changed_at = -1e9
        self._flash_until = 0.0
        self._flash_return: str | None = None
        self._manual: str | None = None
        self._manual_until = 0.0

    # ----------------------------------------------------------------- input
    @staticmethod
    def target_for(feed_alive: bool, paused: bool, wanted_level: int) -> str:
        if not feed_alive:
            return "idle"
        if paused:
            return "pause_menu"
        if wanted_level >= 4:
            return "wanted_chase_high"
        if wanted_level >= 1:
            return "wanted_chase"
        return "night_cruise"

    def set_manual(self, scene: str | None, now: float) -> None:
        """Hold a scene by hand. None returns control to the game state."""
        if scene is None or scene == "auto":
            self._manual = None
            return
        if scene not in SCENES:
            raise ValueError(f"unknown scene: {scene}")
        self._manual, self._manual_until = scene, now + MANUAL_HOLD_SECONDS

    @property
    def manual(self) -> str | None:
        return self._manual

    def flash(self, scene: str, now: float) -> str | None:
        """Show a short accent scene, then return to whatever was showing."""
        if self.frozen or not self.enabled or scene not in SCENES:
            return None
        if self.current != scene:
            self._flash_return = self.current
        self._flash_until = now + FLASH_SECONDS
        self.current, self._changed_at = scene, now
        return scene

    # ------------------------------------------------------------------ tick
    def update(self, now: float, feed_alive: bool, paused: bool, wanted_level: int) -> str | None:
        """Advance the engine. Returns a scene name when the room should change, else None."""
        if self.frozen:
            return None
        if not self.enabled:
            # Sync switched off: give the room back once, then stay quiet.
            if self.current not in (None, "idle"):
                self.current, self._changed_at = "idle", now
                return "idle"
            return None
        if self._flash_until:
            if now < self._flash_until:
                return None
            self._flash_until = 0.0
            self.current, self._changed_at = None, -1e9  # force the right scene to be re-applied
        if self._manual and now >= self._manual_until:
            self._manual = None
        target = self._manual or self.target_for(feed_alive, paused, wanted_level)
        if target == self.current:
            self._candidate = None
            return None
        if self._manual:
            self.current, self._changed_at, self._candidate = target, now, None
            return target
        if target != self._candidate:
            self._candidate, self._candidate_since = target, now
        chase = ("wanted_chase", "wanted_chase_high")
        dwell = ENTER_DWELL.get(target, 1.0)
        if self.current in EXIT_DWELL and not (self.current in chase and target in chase):
            dwell = max(dwell, EXIT_DWELL[self.current])
        if self.current is None:
            dwell = 0.0  # first scene after start-up or after a flash: no reason to wait
        if now - self._candidate_since < dwell or now - self._changed_at < COOLDOWN:
            return None
        self.current, self._changed_at, self._candidate = target, now, None
        return target

    def status(self) -> dict[str, Any]:
        return {
            "scene": self.current,
            "label": SCENES[self.current].label if self.current in SCENES else "",
            "enabled": self.enabled,
            "frozen": self.frozen,
            "manual": self._manual,
        }
