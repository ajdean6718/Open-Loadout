"""HudWatcher: turns frames into a debounced picture of the game state.

Runs locally a few times a second. Star counting is pure pixel math and runs
on every look. Text reading (zone, cash, pause menu, banners) is throttled and
skipped entirely when a region has not changed since the last read.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

from . import hud
from .location import ZoneResolver
from .minimap import MinimapLocator
from .ocr import OcrEngine


@dataclass
class Observation:
    """What the watcher believes right now."""

    wanted_level: int = 0
    paused: bool = False
    zone: str = ""
    region: str = ""
    street: str = ""
    zone_known: bool = False
    cash: int | None = None
    x: float | None = None
    y: float | None = None
    heading: float | None = None
    gps_confidence: float = 0.0
    position_source: str = "none"   # none | zone | gps
    banner_event: str | None = None  # set only on the look where a banner first appears
    banner_text: str = ""
    banner_other: str = ""           # unclassified banner text, set once per new text (mission titles)
    ocr: str = "none"
    gps: str = "off"                 # off | searching | locked

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class _Debounce:
    """A value only changes after it has been seen steadily for `hold` seconds."""

    def __init__(self, initial: Any, hold_up: float, hold_down: float | None = None):
        self.value = initial
        self.hold_up = hold_up
        self.hold_down = hold_up if hold_down is None else hold_down
        self._candidate: Any = initial
        self._since = 0.0

    def update(self, raw: Any, now: float) -> Any:
        if raw == self.value:
            self._candidate = raw
            return self.value
        if raw != self._candidate:
            self._candidate, self._since = raw, now
        rising = _rank(raw) > _rank(self.value)
        if now - self._since >= (self.hold_up if rising else self.hold_down):
            self.value = raw
        return self.value


def _rank(value: Any) -> float:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    return 1.0 if value else 0.0


@dataclass
class _Throttle:
    interval: float
    last: float = -1e9
    signature: np.ndarray | None = None
    lines: list[str] = field(default_factory=list)
    read_at: float = -1e9

    def due(self, now: float) -> bool:
        return now - self.last >= self.interval


class HudWatcher:
    def __init__(
        self,
        rois: dict[str, Any],
        ocr: OcrEngine,
        resolver: ZoneResolver,
        locator: MinimapLocator | None = None,
    ):
        self.ocr = ocr
        self.resolver = resolver
        self.locator = locator
        self.set_rois(rois)
        self.obs = Observation(ocr=ocr.name, gps="searching" if locator else "off")
        # Stars blink while police search, so dropping takes longer than rising.
        self._wanted = _Debounce(0, hold_up=0.5, hold_down=2.5)
        self._paused = _Debounce(False, hold_up=0.4, hold_down=0.4)
        self._text = {
            "zone": _Throttle(1.0),
            "cash": _Throttle(2.0),
            "pause": _Throttle(0.7),
            "banner": _Throttle(0.5),
        }
        self._zone_candidate: tuple[str, float] | None = None
        self._banner_active: str | None = None
        self._banner_clear_at = 0.0
        self._banner_other = ""
        self._gps_at = -1e9
        self._gps_misses = 0

    def set_rois(self, rois: dict[str, Any]) -> None:
        self.rois = rois["rois"]
        self.detectors = rois.get("detectors", {})
        for throttle in getattr(self, "_text", {}).values():
            throttle.signature = None

    def set_locator(self, locator: MinimapLocator | None) -> None:
        self.locator = locator
        self.obs.gps = "searching" if locator else "off"

    # ----------------------------------------------------------------- core
    def _read(self, key: str, frame: np.ndarray, now: float) -> list[str] | None:
        """OCR a ROI if it is due and its pixels changed. None means "not looked at this time"."""
        throttle = self._text[key]
        if not throttle.due(now):
            return None
        throttle.last = now
        region = hud.crop(frame, self.rois[key])
        sig = hud.signature(region)
        if not hud.changed(throttle.signature, sig) and now - throttle.read_at < 6.0:
            return throttle.lines  # unchanged pixels, reuse the last answer
        throttle.signature, throttle.read_at = sig, now
        throttle.lines = self.ocr.read(region)
        return throttle.lines

    def analyze(self, frame: np.ndarray, now: float | None = None) -> Observation:
        now = time.monotonic() if now is None else now
        obs = self.obs
        obs.banner_event = None
        obs.banner_other = ""

        # Pause menu first: while paused the HUD is hidden, so freeze the rest.
        pause_lines = self._read("pause", frame, now)
        if pause_lines is not None:
            obs.paused = self._paused.update(hud.detect_pause(pause_lines, self.detectors.get("pause")), now)
        if obs.paused:
            return obs

        raw_wanted = hud.detect_wanted(hud.crop(frame, self.rois["wanted"]), self.detectors.get("wanted"))
        obs.wanted_level = self._wanted.update(raw_wanted, now)

        zone_lines = self._read("zone", frame, now)
        if zone_lines:
            self._update_zone(zone_lines, now)

        cash_lines = self._read("cash", frame, now)
        if cash_lines:
            cash = hud.parse_cash(cash_lines)
            if cash is not None:
                obs.cash = cash

        banner_lines = self._read("banner", frame, now)
        if banner_lines is not None:
            event, text = hud.classify_banner(banner_lines, self.detectors.get("banner"))
            if event:
                self._banner_clear_at = now + 6.0
                if event != self._banner_active:   # fire once per banner
                    self._banner_active = event
                    obs.banner_event, obs.banner_text = event, text
            else:
                if now >= self._banner_clear_at:
                    self._banner_active = None
                if len(text) >= 5 and text != self._banner_other:
                    self._banner_other = text
                    obs.banner_other = text

        self._update_gps(frame, now)
        return obs

    def _update_zone(self, lines: list[str], now: float) -> None:
        read = self.resolver.resolve(lines)
        if read is None:
            return
        obs = self.obs
        if read.zone == obs.zone:
            if read.street:
                obs.street = read.street
            self._zone_candidate = None
            return
        # Known zones switch after two matching reads, unknown text needs three.
        needed = 2 if read.known else 3
        if self._zone_candidate and self._zone_candidate[0] == read.zone:
            count = self._zone_candidate[1] + 1
        else:
            count = 1
        self._zone_candidate = (read.zone, count)
        if count >= needed or not obs.zone and read.known:
            obs.zone, obs.region, obs.street, obs.zone_known = read.zone, read.region, read.street, read.known
            self._zone_candidate = None
            if obs.position_source != "gps" and read.x is not None:
                obs.x, obs.y, obs.heading, obs.position_source = read.x, read.y, None, "zone"

    def _update_gps(self, frame: np.ndarray, now: float) -> None:
        if self.locator is None or now - self._gps_at < 2.0:
            return
        self._gps_at = now
        obs = self.obs
        fix = self.locator.locate(hud.crop(frame, self.rois["minimap"]))
        if fix is None:
            self._gps_misses += 1
            if self._gps_misses >= 4:
                obs.gps = "searching"
                if obs.position_source == "gps":
                    obs.position_source, obs.heading, obs.gps_confidence = "zone", None, 0.0
            return
        self._gps_misses = 0
        obs.x, obs.y, obs.heading = fix.x, fix.y, fix.heading
        obs.gps_confidence, obs.position_source, obs.gps = fix.confidence, "gps", "locked"
