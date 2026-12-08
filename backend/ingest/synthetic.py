"""Synthetic GTA-style test frames.

Draws a moving 16:9 scene with the HUD elements the watcher looks for: wanted
stars (top right), cash (under the stars), street and zone text (bottom right),
a minimap (bottom left), event banners and a pause menu. The layout matches
`config/rois.default.json`, so every detector can be exercised with no console.

These frames are stand-ins. The real game's HUD will differ a little, which is
what the calibration wizard is for.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace
from functools import lru_cache
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

WORLD = 10000.0
MINIMAP_WORLD_RADIUS = 420.0  # world units from the minimap center to its edge


@dataclass
class Scene:
    wanted: int = 0
    zone: str = "Ocean Beach"
    street: str = "Ocean Drive"
    cash: int | None = 1200
    paused: bool = False
    banner: str | None = None
    x: float = 8350.0
    y: float = 6900.0
    heading: float = 0.0     # degrees, 0 = north, clockwise
    show_zone: bool = True
    max_stars: int = 6

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@lru_cache(maxsize=8)
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


@lru_cache(maxsize=2)
def make_synthetic_map(size: int = 4096, seed: int = 6) -> np.ndarray:
    """A feature-rich fake city map (BGR) for testing the minimap GPS matcher."""
    rng = np.random.default_rng(seed)
    img = np.full((size, size, 3), (58, 52, 46), np.uint8)
    # Water on the east and south edges.
    cv2.rectangle(img, (int(size * 0.9), 0), (size, size), (120, 84, 40), -1)
    cv2.rectangle(img, (0, int(size * 0.95)), (size, size), (120, 84, 40), -1)
    # City blocks with varied tones.
    step = size // 64
    for gy in range(0, size, step):
        for gx in range(0, int(size * 0.9), step):
            if rng.random() < 0.72:
                tone = int(rng.integers(70, 150))
                tint = int(rng.integers(-18, 18))
                pad = int(rng.integers(3, step // 3))
                w = int(rng.integers(step // 3, step - pad))
                h = int(rng.integers(step // 3, step - pad))
                cv2.rectangle(img, (gx + pad, gy + pad), (gx + pad + w, gy + pad + h), (tone + tint, tone, tone - tint), -1)
                if rng.random() < 0.35:
                    cv2.circle(img, (gx + step // 2, gy + step // 2), int(rng.integers(3, 9)), (200, 210, 215), -1)
    # Roads: a jittered grid plus diagonals so no two neighborhoods look alike.
    for i in range(0, size, step * 2):
        offset = int(rng.integers(-step // 2, step // 2))
        width = int(rng.integers(3, 9))
        cv2.line(img, (i + offset, 0), (i - offset, size), (212, 214, 216), width)
        cv2.line(img, (0, i - offset), (size, i + offset), (212, 214, 216), width)
    for _ in range(26):
        p1 = (int(rng.integers(0, size)), int(rng.integers(0, size)))
        p2 = (int(rng.integers(0, size)), int(rng.integers(0, size)))
        cv2.line(img, p1, p2, (236, 226, 170), int(rng.integers(4, 12)))
    for _ in range(140):
        c = (int(rng.integers(0, size)), int(rng.integers(0, size)))
        cv2.circle(img, c, int(rng.integers(6, 30)), (60, int(rng.integers(110, 160)), 70), -1)
    return img


def _star_points(cx: float, cy: float, r: float) -> np.ndarray:
    pts = []
    for i in range(10):
        radius = r if i % 2 == 0 else r * 0.45
        angle = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return np.array(pts, np.int32)


class SyntheticRenderer:
    """Renders a Scene to a BGR frame. `rois` are the normalized HUD boxes to draw into."""

    def __init__(self, width: int = 1920, height: int = 1080, rois: dict[str, dict[str, float]] | None = None):
        self.width, self.height = width, height
        self.rois = rois or _DEFAULT_ROIS
        self._bg = self._make_background()
        self._map = None

    def _box(self, key: str) -> tuple[int, int, int, int]:
        r = self.rois[key]
        return (int(r["x"] * self.width), int(r["y"] * self.height), int(r["w"] * self.width), int(r["h"] * self.height))

    def _make_background(self) -> np.ndarray:
        h, w = self.height, self.width
        ramp = np.linspace(0, 1, h, dtype=np.float32)[:, None]
        sky = np.stack([70 - 40 * ramp, 48 + 20 * ramp, 60 + 70 * ramp], axis=2)  # dusk, BGR
        bg = np.repeat(sky, w, axis=1).astype(np.uint8)
        rng = np.random.default_rng(11)
        horizon = int(h * 0.56)
        x = 0
        while x < w:  # skyline
            bw = int(rng.integers(w // 40, w // 14))
            bh = int(rng.integers(h // 12, h // 3))
            tone = int(rng.integers(24, 52))
            cv2.rectangle(bg, (x, horizon - bh), (x + bw, horizon), (tone + 8, tone, tone + 4), -1)
            for wy in range(horizon - bh + 8, horizon - 6, max(10, h // 60)):
                for wx in range(x + 6, x + bw - 6, max(10, w // 120)):
                    if rng.random() < 0.22:
                        cv2.rectangle(bg, (wx, wy), (wx + 3, wy + 4), (120, 170, 190), -1)
            x += bw + int(rng.integers(2, 14))
        cv2.rectangle(bg, (0, horizon), (w, h), (36, 34, 34), -1)  # road
        return bg

    def render(self, scene: Scene, t: float = 0.0) -> np.ndarray:
        frame = self._bg.copy()
        h, w = self.height, self.width
        horizon = int(h * 0.56)
        # Moving lane dashes so the feed is visibly live.
        phase = (t * 0.9) % 1.0
        for i in range(9):
            depth = ((i + phase) / 9) ** 2
            y = int(horizon + depth * (h - horizon))
            half = int(4 + depth * w * 0.02)
            length = int(6 + depth * h * 0.07)
            cv2.rectangle(frame, (w // 2 - half, y), (w // 2 + half, min(h - 1, y + length)), (150, 190, 205), -1)
        if scene.paused:
            self._draw_pause(frame)
        else:
            self._draw_minimap(frame, scene)
            self._draw_stars(frame, scene)
            self._draw_text_layers(frame, scene)
        return frame

    # ------------------------------------------------------------- elements
    def _draw_stars(self, frame: np.ndarray, scene: Scene) -> None:
        x, y, w, h = self._box("wanted")
        n = scene.max_stars
        r = min(h * 0.40, w / (n * 2.6))
        gap = w / n
        for i in range(n):
            cx = x + w - gap * (i + 0.5)   # fill from the right, like the game
            cy = y + h / 2
            pts = _star_points(cx, cy, r)
            if i < scene.wanted:
                cv2.fillPoly(frame, [pts], (255, 255, 255), lineType=cv2.LINE_AA)
            else:
                cv2.polylines(frame, [pts], True, (74, 74, 74), 2, lineType=cv2.LINE_AA)

    def _draw_minimap(self, frame: np.ndarray, scene: Scene) -> None:
        x, y, w, h = self._box("minimap")
        if self._map is None:
            self._map = make_synthetic_map()
        world_map = self._map
        scale = world_map.shape[1] / WORLD
        radius_px = MINIMAP_WORLD_RADIUS * scale
        # Rotate the map around the player so "up" is the direction of travel.
        center = (scene.x * scale, scene.y * scale)
        zoom = (w / 2) / radius_px
        matrix = cv2.getRotationMatrix2D(center, scene.heading, zoom)
        matrix[0, 2] += w / 2 - center[0]
        matrix[1, 2] += h / 2 - center[1]
        crop = cv2.warpAffine(world_map, matrix, (w, h), flags=cv2.INTER_LINEAR, borderValue=(40, 36, 32))
        # Player arrow.
        cx, cy = w // 2, h // 2
        arrow = np.array([(cx, cy - 9), (cx - 6, cy + 7), (cx, cy + 3), (cx + 6, cy + 7)], np.int32)
        cv2.fillPoly(crop, [arrow], (255, 255, 255), lineType=cv2.LINE_AA)
        frame[y : y + h, x : x + w] = crop
        cv2.rectangle(frame, (x, y), (x + w, y + h), (20, 20, 20), 2)

    def _draw_text_layers(self, frame: np.ndarray, scene: Scene) -> None:
        image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(image)

        def shadowed(xy: tuple[float, float], text: str, font: Any, fill: tuple[int, int, int], anchor: str) -> None:
            draw.text((xy[0] + 2, xy[1] + 2), text, font=font, fill=(0, 0, 0), anchor=anchor)
            draw.text(xy, text, font=font, fill=fill, anchor=anchor)

        if scene.cash is not None:
            x, y, w, bh = self._box("cash")
            shadowed((x + w - 6, y + bh / 2), f"${scene.cash:,}", _font(int(bh * 0.72)), (214, 240, 214), "rm")
        if scene.show_zone and scene.zone:
            x, y, w, bh = self._box("zone")
            if scene.street:
                shadowed((x + w - 8, y + bh * 0.27), scene.street, _font(int(bh * 0.34)), (232, 232, 232), "rm")
            shadowed((x + w - 8, y + bh * 0.72), scene.zone, _font(int(bh * 0.44)), (255, 255, 255), "rm")
        if scene.banner:
            x, y, w, bh = self._box("banner")
            upper = scene.banner.upper()
            color = (240, 200, 70)
            if "WASTED" in upper or "BUSTED" in upper:
                color = (225, 60, 60)
            draw.rectangle((0, y + bh * 0.18, self.width, y + bh * 0.82), fill=(8, 8, 10))
            size = int(min(bh * 0.44, w / max(len(upper), 1) * 1.55))
            draw.text((x + w / 2, y + bh / 2), upper, font=_font(size), fill=color, anchor="mm")
        frame[:] = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)

    def _draw_pause(self, frame: np.ndarray) -> None:
        frame[:] = (frame.astype(np.float32) * 0.22).astype(np.uint8)
        image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(image)
        x, y, w, h = self._box("pause")
        tabs = ["MAP", "BRIEF", "STATS", "SETTINGS", "GAME"]
        slot = w / len(tabs)
        font = _font(int(h * 0.5))
        for i, tab in enumerate(tabs):
            draw.text((x + slot * i + 10, y + h / 2), tab, font=font, fill=(245, 245, 245), anchor="lm")
        draw.line((x, y + h, x + w, y + h), fill=(245, 245, 245), width=2)
        draw.text((self.width / 2, self.height * 0.5), "PAUSED", font=_font(int(self.height * 0.06)), fill=(200, 200, 200), anchor="mm")
        frame[:] = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)


_DEFAULT_ROIS = {
    "minimap": {"x": 0.015, "y": 0.745, "w": 0.165, "h": 0.235},
    "wanted": {"x": 0.79, "y": 0.03, "w": 0.195, "h": 0.06},
    "cash": {"x": 0.79, "y": 0.095, "w": 0.195, "h": 0.05},
    "zone": {"x": 0.68, "y": 0.875, "w": 0.305, "h": 0.1},
    "banner": {"x": 0.2, "y": 0.36, "w": 0.6, "h": 0.24},
    "pause": {"x": 0.03, "y": 0.035, "w": 0.6, "h": 0.085},
}

# ------------------------------------------------------------- demo timeline
# (seconds into the loop, changes applied at that moment)
DEMO_TIMELINE: list[tuple[float, dict[str, Any]]] = [
    (0, {"zone": "Ocean Beach", "street": "Ocean Drive", "cash": 1200, "wanted": 0, "paused": False, "banner": None, "x": 8350, "y": 6900}),
    (14, {"zone": "Little Cuba", "street": "8th Street", "x": 7700, "y": 6650}),
    (26, {"cash": 7400}),
    (36, {"wanted": 1}),
    (41, {"wanted": 2}),
    (47, {"wanted": 3}),
    (56, {"wanted": 0, "zone": "Southside", "street": "SW 3rd Avenue", "x": 7750, "y": 7150}),
    (66, {"paused": True}),
    (73, {"paused": False}),
    (76, {"banner": "MISSION PASSED"}),
    (82, {"banner": None, "cash": 9900}),
    (86, {"zone": "Downtown", "street": "Bayshore Avenue", "x": 7950, "y": 6400}),
    (94, {"banner": "ARMED ROBBERY"}),
    (99, {"banner": None}),
    (102, {"zone": "VC Port", "street": "Harbor Road", "x": 8050, "y": 7350}),
    (112, {"cash": 300}),
]
DEMO_LENGTH = 124.0


class DemoDirector:
    """Plays the demo timeline on a loop, or holds a manually set scene."""

    def __init__(self) -> None:
        self.manual: Scene | None = None

    def scene_at(self, t: float) -> Scene:
        if self.manual is not None:
            return self.manual
        loop_t = t % DEMO_LENGTH
        scene = Scene()
        for at, changes in DEMO_TIMELINE:
            if loop_t >= at:
                scene = replace(scene, **changes)
        # Drift around the zone anchor so the minimap moves.
        angle = t * 0.12
        return replace(scene, x=scene.x + 120 * math.cos(angle), y=scene.y + 120 * math.sin(angle), heading=(math.degrees(angle) + 90) % 360)

    def set_manual(self, changes: dict[str, Any] | None, base: Scene | None = None) -> Scene | None:
        if changes is None:
            self.manual = None
            return None
        current = self.manual or base or Scene()
        allowed = {k: v for k, v in changes.items() if k in Scene.__dataclass_fields__}
        if "wanted" in allowed:
            allowed["wanted"] = max(0, min(6, int(allowed["wanted"])))
        if "banner" in allowed and not allowed["banner"]:
            allowed["banner"] = None
        self.manual = replace(current, **allowed)
        return self.manual
