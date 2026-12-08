"""Pixel-level HUD detectors. Pure functions over ROI crops, easy to test."""

from __future__ import annotations

import difflib
import re
from typing import Any

import cv2
import numpy as np


def crop(frame: np.ndarray, roi: dict[str, float]) -> np.ndarray:
    """Cut a normalized ROI box out of a frame."""
    h, w = frame.shape[:2]
    x0 = int(max(0.0, roi["x"]) * w)
    y0 = int(max(0.0, roi["y"]) * h)
    x1 = int(min(1.0, roi["x"] + roi["w"]) * w)
    y1 = int(min(1.0, roi["y"] + roi["h"]) * h)
    return frame[y0:max(y1, y0 + 1), x0:max(x1, x0 + 1)]


def signature(image: np.ndarray) -> np.ndarray:
    """Tiny grayscale thumbnail used to tell whether a ROI changed since the last look."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    return cv2.resize(gray, (48, 12), interpolation=cv2.INTER_AREA).astype(np.int16)


def changed(a: np.ndarray | None, b: np.ndarray, tolerance: float = 6.0, local: float = 16.0) -> bool:
    """True when the ROI moved overall, or a small part of it changed a lot (one digit, one word)."""
    if a is None or a.shape != b.shape:
        return True
    diff = np.abs(a - b)
    if float(diff.mean()) > tolerance:
        return True
    strongest = np.partition(diff.ravel(), -8)[-8:]  # the eight cells that changed most
    return float(strongest.mean()) > local


# ------------------------------------------------------------------- wanted
def detect_wanted(roi: np.ndarray, cfg: dict[str, Any] | None = None) -> int:
    """Count lit wanted stars in the wanted ROI.

    Lit stars are bright and nearly colorless. We keep blobs of a plausible
    size, then require them to sit on one row and be similar in size, which
    rejects clouds, headlights and other bright scenery.
    """
    cfg = cfg or {}
    max_stars = int(cfg.get("max_stars", 6))
    if roi.size == 0:
        return 0
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(
        hsv,
        (0, 0, int(cfg.get("min_value", 205))),
        (180, int(cfg.get("max_saturation", 70)), 255),
    )
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    h, w = mask.shape
    area = float(h * w)
    count, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    blobs = []
    for i in range(1, count):
        bw, bh, pixels = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT], stats[i, cv2.CC_STAT_AREA]
        box_fill = (bw * bh) / area
        if not (float(cfg.get("min_fill", 0.006)) <= box_fill <= float(cfg.get("max_fill", 0.12))):
            continue
        if not (0.6 <= bw / max(bh, 1) <= 1.6):       # stars are roughly square
            continue
        if bh < h * 0.25 or pixels / (bw * bh) < 0.28:  # too small or too hollow
            continue
        blobs.append((centroids[i][0], centroids[i][1], bw * bh))
    if not blobs:
        return 0
    median_y = float(np.median([b[1] for b in blobs]))
    median_area = float(np.median([b[2] for b in blobs]))
    aligned = [
        b for b in blobs
        if abs(b[1] - median_y) <= h * 0.2 and 0.45 <= b[2] / median_area <= 2.2
    ]
    return min(len(aligned), max_stars)


# --------------------------------------------------------------------- text
def normalize_text(text: str) -> str:
    return re.sub(r"[^A-Z0-9 ]+", "", text.upper()).strip()


def parse_cash(lines: list[str]) -> int | None:
    """Read a dollar amount such as "$12,450" from OCR lines."""
    for line in lines:
        cleaned = line.replace("O", "0").replace("o", "0").replace("S", "$", 1) if line[:1] in "Ss" else line
        match = re.search(r"\$\s*([\d][\d,. ]*)", cleaned)
        if not match:
            continue
        digits = re.sub(r"[^\d]", "", match.group(1))
        if digits and len(digits) <= 10:
            return int(digits)
    return None


def detect_pause(lines: list[str], cfg: dict[str, Any] | None = None) -> bool:
    """The pause menu shows a row of tab labels. Enough matching labels means paused."""
    cfg = cfg or {}
    keywords = [k.upper() for k in cfg.get("keywords", ["MAP", "BRIEF", "STATS", "SETTINGS", "GAME"])]
    words = set(normalize_text(" ".join(lines)).split())
    hits = 0
    for keyword in keywords:
        if keyword in words or difflib.get_close_matches(keyword, words, n=1, cutoff=0.84):
            hits += 1
    return hits >= int(cfg.get("min_matches", 2))


def classify_banner(lines: list[str], cfg: dict[str, Any] | None = None) -> tuple[str | None, str]:
    """Map banner text to an event name. Returns (event, cleaned text)."""
    text = normalize_text(" ".join(lines))
    if len(text) < 4:
        return None, ""
    cfg = cfg or _DEFAULT_BANNERS
    squashed = text.replace(" ", "")
    for event, phrases in cfg.items():
        for phrase in phrases:
            target = normalize_text(phrase)
            if target in text or target.replace(" ", "") in squashed:
                return event, text
            # Tolerate a couple of OCR slips on short, distinctive banners.
            window = len(target)
            for start in range(0, max(1, len(text) - window + 1), 2):
                if difflib.SequenceMatcher(None, target, text[start : start + window]).ratio() >= 0.84:
                    return event, text
    return None, text


_DEFAULT_BANNERS = {
    "mission_passed": ["MISSION PASSED", "MISSION COMPLETE"],
    "wasted": ["WASTED"],
    "busted": ["BUSTED"],
    "collectible": ["COLLECTIBLE", "CARD FOUND", "CARD COLLECTED", "PACKAGE", "COLLECTED"],
    "wildlife": ["WILDLIFE", "ANIMAL STUDY", "SPECIES", "STUDIED"],
    "stunt_jump": ["STUNT JUMP"],
}
