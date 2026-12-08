"""Stage 2 location awareness: match the minimap against a full map image.

Uses OpenCV ORB features. The full map is indexed once (in tiles, so features
are spread evenly), then each minimap crop is matched against that index and a
similarity transform is fitted with RANSAC. The transform gives the player's
map position and, because the minimap rotates with the player, the heading.

Positions are reported on the app grid: 0..10000 across the map image in both
directions (x east, y south). Disabled until a map image is available.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("overwatch.gps")
WORLD = 10000.0


@dataclass
class Fix:
    x: float
    y: float
    heading: float      # degrees clockwise from north
    inliers: int
    confidence: float   # 0..1


class MinimapLocator:
    TILE = 512
    PER_TILE = 420
    MIN_INLIERS = 10

    def __init__(self, map_image: np.ndarray, label: str = "map"):
        self.label = label
        gray = cv2.cvtColor(map_image, cv2.COLOR_BGR2GRAY) if map_image.ndim == 3 else map_image
        # Very large maps are downscaled: ORB gains nothing past this size.
        self._scale = 1.0
        longest = max(gray.shape)
        if longest > 6144:
            self._scale = 6144 / longest
            gray = cv2.resize(gray, None, fx=self._scale, fy=self._scale, interpolation=cv2.INTER_AREA)
        self.map_h, self.map_w = gray.shape
        self._orb_tile = cv2.ORB_create(nfeatures=self.PER_TILE, scaleFactor=1.2, nlevels=8)
        self._orb_query = cv2.ORB_create(nfeatures=900, scaleFactor=1.2, nlevels=8)
        points, descriptors = [], []
        overlap = 48
        for ty in range(0, self.map_h, self.TILE):
            for tx in range(0, self.map_w, self.TILE):
                tile = gray[max(0, ty - overlap) : ty + self.TILE + overlap, max(0, tx - overlap) : tx + self.TILE + overlap]
                kps, des = self._orb_tile.detectAndCompute(tile, None)
                if des is None:
                    continue
                ox, oy = max(0, tx - overlap), max(0, ty - overlap)
                points.extend((kp.pt[0] + ox, kp.pt[1] + oy) for kp in kps)
                descriptors.append(des)
        if not descriptors:
            raise ValueError("The map image has no usable detail for matching.")
        self._points = np.array(points, np.float32)
        self._descriptors = np.vstack(descriptors)
        self._matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        self._last: Fix | None = None
        self._pending: Fix | None = None
        log.info("Minimap GPS ready: %s, %d map features", label, len(self._points))

    @classmethod
    def from_file(cls, path: Path) -> "MinimapLocator | None":
        path = Path(path)
        if not path.exists():
            return None
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if image is None:
            log.warning("Could not read map image %s", path)
            return None
        try:
            return cls(image, label=path.name)
        except ValueError as exc:
            log.warning("Map image rejected: %s", exc)
            return None

    @property
    def feature_count(self) -> int:
        return int(len(self._points))

    def locate(self, minimap: np.ndarray) -> Fix | None:
        """Find where a minimap crop sits on the full map."""
        gray = cv2.cvtColor(minimap, cv2.COLOR_BGR2GRAY) if minimap.ndim == 3 else minimap
        if min(gray.shape) < 48:
            return None
        if max(gray.shape) < 360:  # small crops (720p feeds) match better upscaled
            factor = 360 / max(gray.shape)
            gray = cv2.resize(gray, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
        kps, des = self._orb_query.detectAndCompute(gray, None)
        if des is None or len(kps) < self.MIN_INLIERS:
            return None
        pairs = self._matcher.knnMatch(des, self._descriptors, k=2)
        good = [m for pair in pairs if len(pair) == 2 for m, n in [pair] if m.distance < 0.78 * n.distance]
        if len(good) < self.MIN_INLIERS:
            return None
        src = np.float32([kps[m.queryIdx].pt for m in good])
        dst = np.float32([self._points[m.trainIdx] for m in good])
        matrix, inlier_mask = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=4.0)
        if matrix is None or inlier_mask is None:
            return None
        inliers = int(inlier_mask.sum())
        if inliers < self.MIN_INLIERS:
            return None
        scale = math.hypot(matrix[0, 0], matrix[1, 0])
        if not 0.05 <= scale <= 20:
            return None
        center = np.array([gray.shape[1] / 2, gray.shape[0] / 2, 1.0])
        mx, my = matrix @ center
        if not (0 <= mx < self.map_w and 0 <= my < self.map_h):
            return None
        # The minimap is the map rotated by the player's heading, so the fitted
        # rotation is the heading itself.
        heading = math.degrees(math.atan2(matrix[1, 0], matrix[0, 0])) % 360
        fix = Fix(
            x=round(float(mx) / self.map_w * WORLD, 1),
            y=round(float(my) / self.map_h * WORLD, 1),
            heading=round(heading, 1),
            inliers=inliers,
            confidence=round(min(1.0, inliers / 40.0), 2),
        )
        # A weak match far from the last position is suspect. Believe it only when the
        # next look agrees, so a fast travel or respawn still gets picked up.
        if self._last and fix.confidence < 0.5 and math.hypot(fix.x - self._last.x, fix.y - self._last.y) > 1500:
            pending, self._pending = self._pending, fix
            if pending is None or math.hypot(fix.x - pending.x, fix.y - pending.y) > 400:
                return None
        self._pending = None
        self._last = fix
        return fix

    def reset(self) -> None:
        """Forget the last position (new video source, new session)."""
        self._last = self._pending = None
