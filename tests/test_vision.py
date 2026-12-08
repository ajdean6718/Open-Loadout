"""Zero-token HUD watcher, checked against synthetic HUD frames."""

from __future__ import annotations

import shutil

import numpy as np
import pytest

from backend.ingest.synthetic import DemoDirector, Scene, SyntheticRenderer, make_synthetic_map
from backend.vision import hud
from backend.vision.location import ZoneResolver, relative_callout
from backend.vision.minimap import MinimapLocator
from backend.vision.ocr import NullOcr, TesseractOcr, get_engine
from backend.vision.watcher import HudWatcher

from .conftest import ScriptedOcr

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")


@pytest.fixture(scope="module")
def default_rois() -> dict:
    import json

    from backend.config import ROOT

    return json.loads((ROOT / "config" / "rois.default.json").read_text())


@pytest.fixture(scope="module")
def renderer(default_rois) -> SyntheticRenderer:
    return SyntheticRenderer(1920, 1080, default_rois["rois"])


@pytest.fixture(scope="module")
def small_renderer(default_rois) -> SyntheticRenderer:
    return SyntheticRenderer(960, 540, default_rois["rois"])


@pytest.fixture(scope="module")
def shared_locator() -> MinimapLocator:
    return MinimapLocator(make_synthetic_map(), "test map")


@pytest.fixture
def locator(shared_locator) -> MinimapLocator:
    shared_locator.reset()  # building the map index is slow, so share it and clear its memory
    return shared_locator


# ------------------------------------------------------------- wanted stars
@pytest.mark.parametrize("stars", range(7))
def test_wanted_star_count_on_synthetic_frames(renderer, default_rois, stars):
    frame = renderer.render(Scene(wanted=stars))
    roi = hud.crop(frame, default_rois["rois"]["wanted"])
    assert hud.detect_wanted(roi, default_rois["detectors"]["wanted"]) == stars


@pytest.mark.parametrize("stars", (0, 1, 3, 6))
def test_wanted_star_count_survives_a_720p_feed(default_rois, stars):
    frame = SyntheticRenderer(1280, 720, default_rois["rois"]).render(Scene(wanted=stars))
    assert hud.detect_wanted(hud.crop(frame, default_rois["rois"]["wanted"]), default_rois["detectors"]["wanted"]) == stars


def test_wanted_detector_ignores_bright_scenery(default_rois):
    cloud = np.full((70, 380, 3), 245, np.uint8)  # a white sky filling the whole box
    assert hud.detect_wanted(cloud, default_rois["detectors"]["wanted"]) == 0
    assert hud.detect_wanted(np.zeros((0, 0, 3), np.uint8)) == 0


# --------------------------------------------------------------- text rules
def test_cash_parsing():
    assert hud.parse_cash(["$12,450"]) == 12450
    assert hud.parse_cash(["S7,400"]) == 7400, "OCR often reads the dollar sign as S"
    assert hud.parse_cash(["$ 1 200"]) == 1200
    assert hud.parse_cash(["Ocean Drive"]) is None


def test_pause_menu_detection(default_rois):
    cfg = default_rois["detectors"]["pause"]
    assert hud.detect_pause(["MAP  BRIEF  STATS  SETTINGS"], cfg)
    assert hud.detect_pause(["MAP BR1EF STAT5 SETTlNGS GAME"], cfg), "tolerates OCR slips"
    assert not hud.detect_pause(["MAP"], cfg)
    assert not hud.detect_pause([], cfg)


def test_banner_classification(default_rois):
    cfg = default_rois["detectors"]["banner"]
    assert hud.classify_banner(["MISSION PASSED"], cfg)[0] == "mission_passed"
    assert hud.classify_banner(["M1SSION PASSED"], cfg)[0] == "mission_passed"
    assert hud.classify_banner(["WASTED"], cfg)[0] == "wasted"
    assert hud.classify_banner(["BUSTED"], cfg)[0] == "busted"
    assert hud.classify_banner(["Collectible card found"], cfg)[0] == "collectible"
    assert hud.classify_banner(["STUNT JUMP COMPLETED"], cfg)[0] == "stunt_jump"
    event, text = hud.classify_banner(["ARMED ROBBERY"], cfg)
    assert event is None and text == "ARMED ROBBERY"


def test_roi_change_detection_notices_a_digit_change(renderer, default_rois):
    box = default_rois["rois"]["cash"]
    a = hud.signature(hud.crop(renderer.render(Scene(cash=1200)), box))
    b = hud.signature(hud.crop(renderer.render(Scene(cash=1200)), box))
    c = hud.signature(hud.crop(renderer.render(Scene(cash=7400)), box))
    d = hud.signature(hud.crop(renderer.render(Scene(cash=1300)), box))
    assert not hud.changed(a, b)
    assert hud.changed(a, c)
    assert hud.changed(a, d), "even one changed digit is noticed"
    assert hud.changed(None, a)


# -------------------------------------------------------------------- zones
def test_zone_resolver_matches_names_aliases_and_ocr_slips(kb):
    resolver = ZoneResolver(kb.zone_names())
    read = resolver.resolve(["8TH STREET", "LITTLE CUBA"])
    assert read.zone == "Little Cuba" and read.region == "Vice City" and read.known
    assert read.street == "8th Street"
    assert resolver.resolve(["Ocean Drlve", "Ocean Beoch"]).zone == "Ocean Beach"
    unknown = resolver.resolve(["Some Road", "Mystery Flats"])
    assert unknown.zone == "Mystery Flats" and not unknown.known
    assert resolver.resolve(["##", "1"]) is None


def test_relative_callouts_read_like_a_spotter():
    assert relative_callout(0, 0, 0, 0, -200)["phrase"] == "two blocks ahead"
    assert relative_callout(0, 0, 0, 200, -200)["phrase"] == "three blocks ahead on your right"
    assert relative_callout(0, 0, 90, 0, -200)["direction"] == "on your left"
    assert relative_callout(0, 0, 0, 0, 300)["direction"] == "behind you"
    assert relative_callout(0, 0, 0, 10, 10)["phrase"] == "right here"
    assert relative_callout(0, 0, None, 300, 0)["phrase"] == "three blocks east"


# ------------------------------------------------- watcher with scripted OCR
def make_watcher(kb, rois, ocr) -> HudWatcher:
    return HudWatcher(rois, ocr, ZoneResolver(kb.zone_names()))


def test_watcher_debounces_wanted_stars(kb, rois, small_renderer):
    watcher = make_watcher(kb, rois, NullOcr())
    cruise, chase = small_renderer.render(Scene(wanted=0)), small_renderer.render(Scene(wanted=3))
    t = 100.0
    assert watcher.analyze(cruise, t).wanted_level == 0
    assert watcher.analyze(chase, t + 0.1).wanted_level == 0, "one frame is not enough"
    assert watcher.analyze(chase, t + 0.8).wanted_level == 3
    # Stars blink out for a moment while police search: hold the level.
    assert watcher.analyze(cruise, t + 1.2).wanted_level == 3
    assert watcher.analyze(chase, t + 1.6).wanted_level == 3
    assert watcher.analyze(cruise, t + 2.0).wanted_level == 3
    assert watcher.analyze(cruise, t + 5.0).wanted_level == 0


def test_watcher_reads_zone_cash_and_banner_once(kb, rois, small_renderer):
    ocr = ScriptedOcr(rois)
    watcher = make_watcher(kb, rois, ocr)
    ocr.lines = {"zone": ["Ocean Drive", "Ocean Beach"], "cash": ["$1,200"]}
    frame = small_renderer.render(Scene())
    t = 50.0
    obs = watcher.analyze(frame, t)
    assert obs.zone == "Ocean Beach" and obs.region == "Vice City" and obs.cash == 1200
    assert obs.position_source == "zone" and obs.x is not None

    ocr.lines["banner"] = ["MISSION PASSED"]
    passed = small_renderer.render(Scene(banner="MISSION PASSED"))
    events = []
    for i in range(1, 12):
        events.append(watcher.analyze(passed, t + i * 0.6).banner_event)
    assert events.count("mission_passed") == 1, "a banner fires one event, not one per frame"

    ocr.lines["banner"] = []
    for i in range(12, 30):
        watcher.analyze(frame, t + i * 0.6)
    ocr.lines["banner"] = ["MISSION PASSED"]
    again = [watcher.analyze(passed, t + 30 + i * 0.6).banner_event for i in range(4)]
    assert "mission_passed" in again, "a later banner fires again"


def test_watcher_needs_two_reads_to_change_zone(kb, rois, small_renderer):
    ocr = ScriptedOcr(rois)
    watcher = make_watcher(kb, rois, ocr)
    ocr.lines = {"zone": ["Ocean Drive", "Ocean Beach"]}
    t = 10.0
    watcher.analyze(small_renderer.render(Scene()), t)
    ocr.lines = {"zone": ["8th Street", "Little Cuba"]}
    cuba = small_renderer.render(Scene(zone="Little Cuba", street="8th Street"))
    assert watcher.analyze(cuba, t + 1.1).zone == "Ocean Beach"
    assert watcher.analyze(cuba, t + 8.0).zone == "Little Cuba"


def test_watcher_freezes_hud_values_while_paused(kb, rois, small_renderer):
    ocr = ScriptedOcr(rois)
    watcher = make_watcher(kb, rois, ocr)
    chase = small_renderer.render(Scene(wanted=2))
    t = 10.0
    watcher.analyze(chase, t)
    assert watcher.analyze(chase, t + 0.8).wanted_level == 2
    ocr.lines = {"pause": ["MAP BRIEF STATS SETTINGS"]}
    paused = small_renderer.render(Scene(wanted=2, paused=True))
    watcher.analyze(paused, t + 1.6)
    obs = watcher.analyze(paused, t + 2.4)
    assert obs.paused and obs.wanted_level == 2, "the pause menu hides the stars, it does not clear them"


def test_watcher_skips_ocr_when_pixels_do_not_change(kb, rois, small_renderer):
    ocr = ScriptedOcr(rois)
    watcher = make_watcher(kb, rois, ocr)
    ocr.lines = {"cash": ["$1,200"]}
    frame = small_renderer.render(Scene())
    for i in range(10):
        watcher.analyze(frame, 10 + i * 0.5)
    assert ocr.reads.count("cash") == 1, "unchanged pixels reuse the last reading"
    watcher.analyze(frame, 20.0)
    assert ocr.reads.count("cash") == 2, "but every few seconds it looks again to be safe"


def test_watcher_runs_with_no_ocr_engine_at_all(kb, rois, small_renderer):
    watcher = make_watcher(kb, rois, NullOcr())
    obs = watcher.analyze(small_renderer.render(Scene(wanted=1)), 1.0)
    assert obs.ocr == "none" and obs.zone == "" and obs.gps == "off"
    assert get_engine("none").name == "none"


# ---------------------------------------------------------------- minimap GPS
@pytest.mark.parametrize("x,y,heading", [(7700, 6650, 0), (5200, 4300, 90), (2400, 2100, 200)])
def test_minimap_gps_locates_the_player(renderer, default_rois, locator, x, y, heading):
    frame = renderer.render(Scene(x=x, y=y, heading=heading))
    fix = locator.locate(hud.crop(frame, default_rois["rois"]["minimap"]))
    assert fix is not None
    assert abs(fix.x - x) < 120 and abs(fix.y - y) < 120
    assert abs((fix.heading - heading + 180) % 360 - 180) < 12


def test_minimap_gps_rejects_a_frame_without_a_map(locator):
    assert locator.locate(np.zeros((250, 300, 3), np.uint8)) is None
    noise = np.random.default_rng(1).integers(0, 255, (250, 300, 3), dtype=np.uint8)
    assert locator.locate(noise) is None


def test_minimap_gps_follows_a_fast_travel_after_a_second_look(renderer, default_rois, locator):
    box = default_rois["rois"]["minimap"]
    assert locator.locate(hud.crop(renderer.render(Scene(x=2400, y=2100)), box)) is not None
    far = hud.crop(renderer.render(Scene(x=7700, y=6650)), box)
    first, second = locator.locate(far), locator.locate(far)
    assert second is not None and abs(second.x - 7700) < 120
    if first is None:  # a weak match was held back once, then confirmed
        assert second.confidence < 0.5


def test_watcher_upgrades_from_zone_to_gps(kb, default_rois, renderer, locator):
    ocr = ScriptedOcr(default_rois, 1920, 1080)
    ocr.lines = {"zone": ["8th Street", "Little Cuba"]}
    watcher = HudWatcher(default_rois, ocr, ZoneResolver(kb.zone_names()), locator)
    assert watcher.obs.gps == "searching"
    obs = watcher.analyze(renderer.render(Scene(zone="Little Cuba", street="8th Street", x=7700, y=6650)), 5.0)
    assert obs.gps == "locked" and obs.position_source == "gps"
    assert abs(obs.x - 7700) < 120 and obs.heading is not None
    watcher.set_locator(None)
    assert watcher.obs.gps == "off", "GPS switches off cleanly when there is no map"


def test_missing_map_file_disables_gps_gracefully(tmp_path):
    assert MinimapLocator.from_file(tmp_path / "leonida_map.png") is None
    (tmp_path / "broken.png").write_bytes(b"not an image")
    assert MinimapLocator.from_file(tmp_path / "broken.png") is None


# ------------------------------------------------------- real OCR, end to end
@needs_tesseract
def test_tesseract_reads_the_synthetic_hud(kb, default_rois, renderer):
    watcher = HudWatcher(default_rois, TesseractOcr(), ZoneResolver(kb.zone_names()))
    scene = Scene(zone="Little Cuba", street="8th Street", cash=7400, wanted=2)
    frame = renderer.render(scene)
    for i in range(4):
        obs = watcher.analyze(frame, 10 + i * 1.2)
    assert obs.zone == "Little Cuba" and obs.cash == 7400 and obs.wanted_level == 2

    banner = renderer.render(Scene(zone="Little Cuba", street="8th Street", banner="MISSION PASSED"))
    events = [watcher.analyze(banner, 20 + i * 0.6).banner_event for i in range(4)]
    assert "mission_passed" in events

    paused = renderer.render(Scene(paused=True))
    for i in range(4):
        obs = watcher.analyze(paused, 30 + i * 0.8)
    assert obs.paused


def test_demo_timeline_covers_the_states_the_app_reacts_to():
    director = DemoDirector()
    scenes = [director.scene_at(t) for t in range(0, 140)]
    assert any(s.wanted > 0 for s in scenes) and any(s.paused for s in scenes)
    assert any(s.banner == "MISSION PASSED" for s in scenes)
    assert len({s.zone for s in scenes}) >= 2
    assert any((s.cash or 0) > 5000 for s in scenes)
