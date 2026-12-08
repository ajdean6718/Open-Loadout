"""Pick and start the configured video source, falling back to replay if it is not available."""

from __future__ import annotations

import logging
from typing import Any

from ..config import Settings
from .base import FrameGrabber, IngestError, VideoIngest
from .capture_card import CaptureCardIngest, list_capture_devices
from .chiaki import ChiakiIngest
from .replay import ReplayIngest

log = logging.getLogger("overwatch.ingest")

__all__ = [
    "CaptureCardIngest",
    "ChiakiIngest",
    "FrameGrabber",
    "IngestError",
    "ReplayIngest",
    "VideoIngest",
    "build_ingest",
    "list_capture_devices",
    "start_grabber",
]


def build_ingest(settings: Settings, rois: dict[str, Any] | None = None, source: str | None = None) -> VideoIngest:
    source = source or settings.video_source
    if source == "capture_card":
        return CaptureCardIngest(settings.capture_device_index, settings.capture_width, settings.capture_height, settings.capture_fps)
    if source == "chiaki":
        return ChiakiIngest(settings.chiaki_window_title, settings.chiaki_fps)
    return ReplayIngest(settings.replay_file, settings.replay_width, settings.replay_height, settings.replay_fps, rois)


def start_grabber(settings: Settings, rois: dict[str, Any] | None = None) -> tuple[FrameGrabber, str | None]:
    """Start the configured source. On failure, fall back to replay and return the reason."""
    fallback_reason: str | None = None
    ingest = build_ingest(settings, rois)
    grabber = FrameGrabber(ingest)
    try:
        grabber.start()
        return grabber, None
    except IngestError as exc:
        fallback_reason = str(exc)
        log.warning("Video source '%s' unavailable (%s). Falling back to replay mode.", ingest.name, exc)
    replay = ReplayIngest(None, settings.replay_width, settings.replay_height, settings.replay_fps, rois)
    if settings.video_source == "replay" and settings.replay_file:
        # The configured MP4 is missing: synthetic frames still work.
        fallback_reason = fallback_reason or "replay file missing"
    grabber = FrameGrabber(replay)
    grabber.start()
    return grabber, fallback_reason
