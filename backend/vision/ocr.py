"""Local text reading for small HUD crops. No LLM tokens are spent here.

Engines, best first:
- Apple Vision (macOS, via pyobjc): fast and accurate, runs on-device.
- Tesseract (any platform): `brew install tesseract`.
- EasyOCR (optional, heavy): only used if it is already installed.
- None: the app still runs, text-based detectors report "no OCR".
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from typing import Protocol

import cv2
import numpy as np

log = logging.getLogger("overwatch.ocr")


class OcrEngine(Protocol):
    name: str

    def read(self, image: np.ndarray) -> list[str]:
        """Return the text lines found in a BGR image, top to bottom."""
        ...


def prepare(image: np.ndarray, min_height: int = 96) -> np.ndarray:
    """Grayscale, upscale small crops and normalize to dark text on light for OCR."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    h = gray.shape[0]
    if h < min_height:
        scale = min(4.0, min_height / max(h, 1))
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    # HUD text is bright on a darker scene. Keep only the bright strokes.
    threshold = max(150, int(np.percentile(gray, 97)) - 45)
    _, mask = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY)
    return cv2.copyMakeBorder(255 - mask, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)


class NullOcr:
    name = "none"

    def read(self, image: np.ndarray) -> list[str]:
        return []


class TesseractOcr:
    name = "tesseract"

    def __init__(self, binary: str | None = None):
        self.binary = binary or shutil.which("tesseract")
        if not self.binary:
            raise RuntimeError("tesseract is not installed")

    def read(self, image: np.ndarray) -> list[str]:
        ok, png = cv2.imencode(".png", prepare(image))
        if not ok:
            return []
        try:
            out = subprocess.run(
                [self.binary, "stdin", "stdout", "--psm", "6", "-l", "eng"],
                input=png.tobytes(),
                capture_output=True,
                timeout=6,
            ).stdout.decode("utf-8", "replace")
        except (OSError, subprocess.SubprocessError):
            return []
        return [line.strip() for line in out.splitlines() if len(line.strip()) >= 2]


class AppleVisionOcr:
    name = "apple"

    def __init__(self) -> None:
        if sys.platform != "darwin":
            raise RuntimeError("Apple Vision is macOS only")
        import Vision  # type: ignore[import-not-found]
        from Foundation import NSData  # type: ignore[import-not-found]

        self._vision = Vision
        self._nsdata = NSData

    def read(self, image: np.ndarray) -> list[str]:
        h = image.shape[0]
        if h < 64:  # Vision misses very small text
            scale = 64 / max(h, 1)
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        ok, png = cv2.imencode(".png", image)
        if not ok:
            return []
        raw = png.tobytes()
        data = self._nsdata.dataWithBytes_length_(raw, len(raw))
        handler = self._vision.VNImageRequestHandler.alloc().initWithData_options_(data, None)
        request = self._vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(self._vision.VNRequestTextRecognitionLevelFast)
        request.setUsesLanguageCorrection_(False)
        success, _error = handler.performRequests_error_([request], None)
        if not success:
            return []
        lines: list[tuple[float, str]] = []
        for observation in request.results() or []:
            candidates = observation.topCandidates_(1)
            if candidates:
                box = observation.boundingBox()
                # Vision's origin is bottom-left, so sort by descending y for top-to-bottom.
                lines.append((-(box.origin.y + box.size.height), str(candidates[0].string())))
        return [text.strip() for _, text in sorted(lines) if len(text.strip()) >= 2]


class EasyOcr:
    name = "easyocr"

    def __init__(self) -> None:
        import easyocr  # type: ignore[import-not-found]

        self._reader = easyocr.Reader(["en"], gpu=False, verbose=False)

    def read(self, image: np.ndarray) -> list[str]:
        results = self._reader.readtext(image, detail=1, paragraph=False)
        results.sort(key=lambda r: min(p[1] for p in r[0]))
        return [str(r[1]).strip() for r in results if len(str(r[1]).strip()) >= 2]


def get_engine(preference: str = "auto") -> OcrEngine:
    """Build the requested engine, or the best available one for "auto"."""
    order = {
        "auto": ("apple", "tesseract", "easyocr"),
        "apple": ("apple",),
        "tesseract": ("tesseract",),
        "easyocr": ("easyocr",),
        "none": (),
    }.get(preference, ("apple", "tesseract", "easyocr"))
    builders = {"apple": AppleVisionOcr, "tesseract": TesseractOcr, "easyocr": EasyOcr}
    for name in order:
        if name == "easyocr" and preference == "auto":
            try:
                __import__("easyocr")
            except Exception:  # noqa: BLE001 - not installed, do not pull it in
                continue
        try:
            engine = builders[name]()
            log.info("OCR engine: %s", name)
            return engine
        except Exception as exc:  # noqa: BLE001 - try the next engine
            log.debug("OCR engine %s unavailable: %s", name, exc)
    if preference != "none":
        log.warning("No OCR engine available. Zone, cash, pause and banner reading are off.")
    return NullOcr()
