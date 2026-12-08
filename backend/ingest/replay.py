"""Replay source: loop an MP4, or generate synthetic HUD test frames."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .base import IngestError, VideoIngest
from .synthetic import DemoDirector, Scene, SyntheticRenderer


class ReplayIngest(VideoIngest):
    name = "replay"

    def __init__(
        self,
        file: str | None = None,
        width: int = 1920,
        height: int = 1080,
        fps: int = 15,
        rois: dict[str, dict[str, float]] | None = None,
    ):
        self.file = file or None
        self.width, self.height, self._fps = width, height, float(fps)
        self._cap: cv2.VideoCapture | None = None
        self._renderer: SyntheticRenderer | None = None
        self._rois = rois
        self.director = DemoDirector()
        self._t0 = 0.0
        self._next = 0.0
        self._last_scene: Scene | None = None

    @property
    def synthetic(self) -> bool:
        return self.file is None

    @property
    def fps(self) -> float:
        return self._fps

    def open(self) -> None:
        self._t0 = time.monotonic()
        self._next = self._t0
        if self.file:
            path = Path(self.file).expanduser()
            if not path.exists():
                raise IngestError(f"Replay file not found: {path}")
            self._cap = cv2.VideoCapture(str(path))
            if not self._cap.isOpened():
                raise IngestError(f"Could not open replay file: {path}")
            file_fps = self._cap.get(cv2.CAP_PROP_FPS)
            if 1 <= file_fps <= 120:
                self._fps = float(file_fps)
        else:
            self._renderer = SyntheticRenderer(self.width, self.height, self._rois)

    def set_rois(self, rois: dict[str, dict[str, float]]) -> None:
        """Keep the synthetic HUD aligned with the calibrated boxes."""
        self._rois = rois
        if self._renderer is not None:
            self._renderer.rois = rois

    def read(self) -> np.ndarray | None:
        # Pace output to real time so downstream timing matches a live console.
        delay = self._next - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self._next = max(self._next + 1.0 / self._fps, time.monotonic() - 0.5)
        if self._cap is not None:
            ok, frame = self._cap.read()
            if not ok:
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)  # loop
                ok, frame = self._cap.read()
            return frame if ok else None
        assert self._renderer is not None
        t = time.monotonic() - self._t0
        scene = self.director.scene_at(t)
        self._last_scene = scene
        return self._renderer.render(scene, t)

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def current_scene(self) -> Scene | None:
        return self._last_scene

    def describe(self) -> dict[str, Any]:
        return {
            "source": self.name,
            "detail": Path(self.file).name if self.file else "synthetic test frames",
            "synthetic": self.synthetic,
            "manual": self.director.manual is not None,
        }
