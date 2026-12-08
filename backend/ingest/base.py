"""VideoIngest: one interface, three interchangeable sources.

Every source hands back BGR numpy frames. The FrameGrabber runs the source on
its own thread and keeps only the newest frame, so slow consumers (OCR, the
voice agent) never back up the capture.
"""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from typing import Any

import numpy as np


class IngestError(RuntimeError):
    """The source could not be opened or stopped delivering frames."""


class VideoIngest(ABC):
    name: str = "base"

    @abstractmethod
    def open(self) -> None:
        """Acquire the device, window or file. Raise IngestError if it is not available."""

    @abstractmethod
    def read(self) -> np.ndarray | None:
        """Block until the next frame and return it (BGR), or None if no frame is ready."""

    @abstractmethod
    def close(self) -> None: ...

    @property
    def fps(self) -> float:
        return 30.0

    def describe(self) -> dict[str, Any]:
        return {"source": self.name}


class FrameGrabber:
    """Background reader that always exposes the latest frame."""

    DARK_LEVEL = 6.0       # mean brightness below this counts as a black feed
    STALE_AFTER = 3.0      # seconds without a new frame before the feed is "lost"

    def __init__(self, ingest: VideoIngest):
        self.ingest = ingest
        self._frame: np.ndarray | None = None
        self._seq = 0
        self._ts = 0.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._fps = 0.0
        self._dark_since: float | None = None
        self.error: str | None = None

    def start(self) -> None:
        self.ingest.open()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name=f"ingest-{self.ingest.name}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        try:
            self.ingest.close()
        except Exception:  # noqa: BLE001 - closing must never raise
            pass

    def _run(self) -> None:
        window_start, window_frames = time.monotonic(), 0
        failures = 0
        while not self._stop.is_set():
            try:
                frame = self.ingest.read()
            except Exception as exc:  # noqa: BLE001 - keep the thread alive, report it
                self.error = str(exc)
                frame = None
            if frame is None:
                failures += 1
                time.sleep(min(0.05 * failures, 1.0))
                continue
            failures = 0
            self.error = None
            now = time.monotonic()
            with self._lock:
                self._frame = frame
                self._seq += 1
                self._ts = now
            window_frames += 1
            if now - window_start >= 2.0:
                self._fps = window_frames / (now - window_start)
                window_start, window_frames = now, 0
            # Cheap dark-feed check on a sparse sample of the frame.
            if self._seq % 15 == 0:
                level = float(frame[::24, ::24].mean())
                if level < self.DARK_LEVEL:
                    self._dark_since = self._dark_since or now
                else:
                    self._dark_since = None

    def latest(self) -> tuple[np.ndarray | None, int, float]:
        """Return (frame, sequence number, monotonic timestamp)."""
        with self._lock:
            return self._frame, self._seq, self._ts

    @property
    def alive(self) -> bool:
        """True while fresh, non-black frames are arriving."""
        if self._frame is None:
            return False
        now = time.monotonic()
        if now - self._ts > self.STALE_AFTER:
            return False
        return not (self._dark_since and now - self._dark_since > 4.0)

    def status(self) -> dict[str, Any]:
        frame = self._frame
        return {
            **self.ingest.describe(),
            "alive": self.alive,
            "fps": round(self._fps, 1),
            "width": int(frame.shape[1]) if frame is not None else 0,
            "height": int(frame.shape[0]) if frame is not None else 0,
            "dark": bool(self._dark_since),
            "error": self.error,
        }
