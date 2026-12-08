"""Room lighting: scene choice, anti-flicker dwell and cooldown, freeze, and adapter fan-out."""

from __future__ import annotations

import asyncio

from backend.smarthome import scenes
from backend.smarthome.controller import LightsController
from backend.smarthome.hue import rgb_to_xy
from backend.smarthome.scenes import COOLDOWN, ENTER_DWELL, EXIT_DWELL, SCENES, SceneEngine


def settle(engine: SceneEngine, start: float, seconds: float, **state) -> tuple[list[str], float]:
    """Tick the engine at 10 Hz and collect every scene change."""
    changes, t = [], start
    for _ in range(int(seconds * 10)):
        t += 0.1
        scene = engine.update(t, **state)
        if scene:
            changes.append(scene)
    return changes, t


CRUISE = dict(feed_alive=True, paused=False, wanted_level=0)
CHASE = dict(feed_alive=True, paused=False, wanted_level=2)


def test_required_scenes_exist():
    for name in ("wanted_chase", "night_cruise", "pause_menu", "mission_passed", "idle"):
        assert name in SCENES and name in scenes.MANUAL_SCENES
    assert len(SCENES["wanted_chase"].steps) == 2, "the chase scene alternates red and blue"
    assert SCENES["idle"].restore


def test_target_scene_follows_game_state():
    target = SceneEngine.target_for
    assert target(False, False, 3) == "idle"
    assert target(True, True, 3) == "pause_menu"
    assert target(True, False, 1) == "wanted_chase"
    assert target(True, False, 5) == "wanted_chase_high"
    assert target(True, False, 0) == "night_cruise"


def test_scene_needs_a_dwell_before_switching():
    engine = SceneEngine()
    changes, t = settle(engine, 0, 3, **CRUISE)
    assert changes == ["night_cruise"]
    assert engine.update(t + 0.1, **CHASE) is None, "one look at a star is not a chase yet"
    changes, t = settle(engine, t, ENTER_DWELL["wanted_chase"] + COOLDOWN + 0.5, **CHASE)
    assert changes == ["wanted_chase"]


def test_blinking_stars_do_not_flicker_the_room():
    engine = SceneEngine()
    _, t = settle(engine, 0, 3, **CRUISE)
    _, t = settle(engine, t, 4, **CHASE)
    assert engine.current == "wanted_chase"
    changes = []
    for _ in range(12):  # stars blink off and on every half second while police search
        got, t = settle(engine, t, 0.5, **CRUISE)
        changes += got
        got, t = settle(engine, t, 0.5, **CHASE)
        changes += got
    assert changes == [] and engine.current == "wanted_chase"
    changes, t = settle(engine, t, EXIT_DWELL["wanted_chase"] + 2, **CRUISE)
    assert changes == ["night_cruise"], "a real escape does end the chase scene"


def test_cooldown_limits_how_often_the_room_changes():
    engine = SceneEngine()
    _, t = settle(engine, 0, 3, **CRUISE)
    stamps = []
    state = [dict(feed_alive=True, paused=True, wanted_level=0), CRUISE]
    for i in range(40):
        got, t = settle(engine, t, 0.7, **state[i % 2])
        stamps += [t] * len(got)
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    assert all(g >= COOLDOWN - 0.75 for g in gaps)


def test_freeze_holds_the_current_scene():
    engine = SceneEngine()
    _, t = settle(engine, 0, 3, **CRUISE)
    engine.frozen = True
    changes, t = settle(engine, t, 10, **CHASE)
    assert changes == [] and engine.current == "night_cruise"
    assert engine.flash("mission_passed", t) is None
    engine.frozen = False
    changes, _ = settle(engine, t, 4, **CHASE)
    assert changes == ["wanted_chase"]


def test_sync_off_hands_the_room_back_once():
    engine = SceneEngine()
    _, t = settle(engine, 0, 3, **CRUISE)
    engine.enabled = False
    changes, t = settle(engine, t, 5, **CHASE)
    assert changes == ["idle"]


def test_mission_passed_flash_returns_to_the_previous_scene():
    engine = SceneEngine()
    _, t = settle(engine, 0, 3, **CRUISE)
    assert engine.flash("mission_passed", t) == "mission_passed"
    changes, _ = settle(engine, t, scenes.FLASH_SECONDS + 3, **CRUISE)
    assert changes == ["night_cruise"]


def test_manual_scene_overrides_game_state_until_auto():
    engine = SceneEngine()
    _, t = settle(engine, 0, 3, **CRUISE)
    engine.set_manual("pause_menu", t)
    changes, t = settle(engine, t, 3, **CHASE)
    assert changes == ["pause_menu"]
    engine.set_manual("auto", t)
    changes, _ = settle(engine, t, 5, **CHASE)
    assert changes == ["wanted_chase"]


def test_hue_color_conversion_stays_in_gamut():
    for rgb in ((255, 0, 0), (0, 0, 255), (255, 255, 255), (0, 0, 0)):
        x, y = rgb_to_xy(rgb)
        assert 0 <= x <= 1 and 0 <= y <= 1
    assert rgb_to_xy((255, 0, 0))[0] > rgb_to_xy((0, 0, 255))[0]


class FakeAdapter:
    name = "fake"

    def __init__(self, fail: bool = False) -> None:
        self.states, self.restored, self.fail, self.error = [], 0, fail, None

    async def remember_room(self) -> None: ...

    async def apply(self, state) -> None:  # noqa: ANN001
        if self.fail:
            raise RuntimeError("bridge unreachable")
        self.states.append(state)

    async def restore(self) -> None:
        self.restored += 1

    async def close(self) -> None: ...

    def status(self) -> dict:
        return {"adapter": self.name, "connected": not self.fail, "error": self.error}


def test_controller_runs_without_any_lights_and_logs_scenes(settings):
    async def go() -> dict:
        events = []

        async def notify(kind, data):
            events.append((kind, data))

        controller = LightsController(settings, notify)
        result = await controller.set_manual("night_cruise")
        await controller.close()
        assert events, "the HUD is told about scene changes"
        return result

    status = asyncio.run(go())
    assert status["scene"] == "night_cruise" and status["adapters"] == []
    assert status["log"][0]["scene"] == "night_cruise"


def test_controller_survives_a_failing_adapter(settings):
    async def go():
        controller = LightsController(settings)
        good, bad = FakeAdapter(), FakeAdapter(fail=True)
        controller.adapters = [bad, good]
        await controller.set_manual("pause_menu")
        await asyncio.sleep(0.05)
        await controller.set_manual("idle")
        await asyncio.sleep(0.05)
        await controller.close()
        return good

    good = asyncio.run(go())
    assert good.states and good.states[0] == SCENES["pause_menu"].steps[0]
    assert good.restored >= 1, "idle hands the room back to how it was found"
