"""Zero-hardware source: grab frames from a chiaki-ng Remote Play window on macOS.

Two capture paths, tried in order:
1. Quartz window capture through pyobjc (fast, in-process).
2. The built-in `screencapture -l <window id>` command (slower, always present).

Both need Screen Recording permission for the terminal app that runs start.sh
(System Settings > Privacy & Security > Screen Recording). The window can be
behind other windows but must not be minimized.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .base import IngestError, VideoIngest

try:  # pyobjc is only installed on the Mac
    import Quartz  # type: ignore[import-not-found]
except Exception:  # noqa: BLE001
    Quartz = None


def find_window(title_fragment: str) -> dict[str, Any] | None:
    """Find the first on-screen window whose app or title contains the fragment."""
    if Quartz is None:
        return None
    options = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    wanted = title_fragment.lower()
    best: dict[str, Any] | None = None
    for info in Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID) or []:
        owner = str(info.get("kCGWindowOwnerName", ""))
        title = str(info.get("kCGWindowName", ""))
        bounds = info.get("kCGWindowBounds", {})
        width, height = int(bounds.get("Width", 0)), int(bounds.get("Height", 0))
        if wanted in owner.lower() or wanted in title.lower():
            if width < 320 or height < 180:
                continue  # toolbars and tiny helper windows
            candidate = {"id": int(info["kCGWindowNumber"]), "owner": owner, "title": title, "width": width, "height": height}
            if best is None or width * height > best["width"] * best["height"]:
                best = candidate
    return best


def _letterbox_crop(frame: np.ndarray) -> np.ndarray:
    """Trim the window title bar and black bars so HUD boxes line up with a 16:9 picture."""
    h, w = frame.shape[:2]
    target = 16 / 9
    if abs(w / h - target) < 0.02:
        return frame
    if w / h > target:  # too wide: bars left and right
        new_w = int(h * target)
        x0 = (w - new_w) // 2
        return frame[:, x0 : x0 + new_w]
    new_h = int(w / target)  # too tall: title bar on top, keep the bottom
    return frame[h - new_h :, :]


class ChiakiIngest(VideoIngest):
    name = "chiaki"

    def __init__(self, window_title: str = "chiaki", fps: int = 8):
        self.window_title = window_title
        self._fps = float(fps)
        self._window: dict[str, Any] | None = None
        self._next = 0.0
        self._use_cli = False
        self._tmp = Path(tempfile.gettempdir()) / "overwatch_chiaki.jpg"
        self._misses = 0

    @property
    def fps(self) -> float:
        return self._fps

    def open(self) -> None:
        if sys.platform != "darwin":
            raise IngestError("Chiaki window capture only works on macOS.")
        if Quartz is None:
            raise IngestError("pyobjc-framework-Quartz is not installed. Run start.sh once to install the Mac extras.")
        self._window = find_window(self.window_title)
        if self._window is None:
            raise IngestError(f"No open window matching '{self.window_title}'. Start chiaki-ng and connect to the PS5 first.")
        if self._grab() is None:
            raise IngestError("Found the chiaki window but could not capture it. Grant Screen Recording permission.")
        self._next = time.monotonic()

    def _grab_quartz(self) -> np.ndarray | None:
        assert self._window is not None and Quartz is not None
        create = getattr(Quartz, "CGWindowListCreateImage", None)
        if create is None:
            return None
        image = create(
            Quartz.CGRectNull,
            Quartz.kCGWindowListOptionIncludingWindow,
            self._window["id"],
            Quartz.kCGWindowImageBoundsIgnoreFraming | Quartz.kCGWindowImageNominalResolution,
        )
        if image is None:
            return None
        width, height = Quartz.CGImageGetWidth(image), Quartz.CGImageGetHeight(image)
        if width < 16 or height < 16:
            return None
        data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(image))
        stride = Quartz.CGImageGetBytesPerRow(image)
        buffer = np.frombuffer(bytes(data), dtype=np.uint8).reshape(height, stride)[:, : width * 4]
        return np.ascontiguousarray(buffer.reshape(height, width, 4)[:, :, :3])  # BGRA -> BGR

    def _grab_cli(self) -> np.ndarray | None:
        assert self._window is not None
        try:
            subprocess.run(
                ["screencapture", "-x", "-o", "-t", "jpg", "-l", str(self._window["id"]), str(self._tmp)],
                check=True,
                capture_output=True,
                timeout=4,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return cv2.imread(str(self._tmp))

    def _grab(self) -> np.ndarray | None:
        frame = None
        if not self._use_cli:
            try:
                frame = self._grab_quartz()
            except Exception:  # noqa: BLE001 - API removed or permission denied
                frame = None
            if frame is None:
                self._use_cli = True
        if frame is None:
            frame = self._grab_cli()
        return _letterbox_crop(frame) if frame is not None else None

    def read(self) -> np.ndarray | None:
        delay = self._next - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self._next = max(self._next + 1.0 / self._fps, time.monotonic() - 0.5)
        frame = self._grab()
        if frame is None:
            self._misses += 1
            if self._misses % 20 == 0:  # the window may have been reopened
                self._window = find_window(self.window_title) or self._window
            return None
        self._misses = 0
        return frame

    def close(self) -> None:
        self._tmp.unlink(missing_ok=True)

    def describe(self) -> dict[str, Any]:
        detail = "searching for window"
        if self._window:
            method = "screencapture" if self._use_cli else "quartz"
            detail = f"{self._window['owner']} {self._window['width']}x{self._window['height']} via {method}"
        return {"source": self.name, "detail": detail}
