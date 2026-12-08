"""USB HDMI capture card source (the primary hardware mode).

Reads the card through OpenCV. On macOS that means AVFoundation, where a
capture card shows up like a webcam. macOS asks for Camera permission the first
time: grant it to the terminal app that runs start.sh.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from typing import Any

import cv2
import numpy as np

from .base import IngestError, VideoIngest


def list_capture_devices() -> list[dict[str, Any]]:
    """Best-effort list of video devices, for the Setup wizard."""
    devices: list[dict[str, Any]] = []
    if sys.platform == "darwin" and shutil.which("system_profiler"):
        try:
            out = subprocess.run(
                ["system_profiler", "SPCameraDataType", "-json"], capture_output=True, text=True, timeout=8
            ).stdout
            for index, cam in enumerate(json.loads(out).get("SPCameraDataType", [])):
                devices.append({"index": index, "name": cam.get("_name", f"Device {index}")})
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    if not devices:
        for index in range(4):
            cap = cv2.VideoCapture(index)
            if cap.isOpened():
                devices.append({"index": index, "name": f"Video device {index}"})
            cap.release()
    return devices


class CaptureCardIngest(VideoIngest):
    name = "capture_card"

    def __init__(self, device_index: int = 0, width: int = 1920, height: int = 1080, fps: int = 30):
        self.device_index = device_index
        self.width, self.height, self._fps = width, height, float(fps)
        self._cap: cv2.VideoCapture | None = None

    @property
    def fps(self) -> float:
        return self._fps

    def open(self) -> None:
        backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY
        cap = cv2.VideoCapture(self.device_index, backend)
        if not cap.isOpened():
            cap.release()
            raise IngestError(
                f"No capture device at index {self.device_index}. Check the USB cable and Camera permission."
            )
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, self._fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        ok, _ = cap.read()
        if not ok:
            cap.release()
            raise IngestError("Capture device opened but returned no picture. Is the PS5 on and HDCP switched off?")
        reported = cap.get(cv2.CAP_PROP_FPS)
        if 1 <= reported <= 120:
            self._fps = float(reported)
        self._cap = cap

    def read(self) -> np.ndarray | None:
        if self._cap is None:
            return None
        ok, frame = self._cap.read()
        return frame if ok else None

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def describe(self) -> dict[str, Any]:
        return {"source": self.name, "detail": f"device {self.device_index}"}
