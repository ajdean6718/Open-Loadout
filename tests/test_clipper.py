"""Rolling ring buffer and instant clips, using the real ffmpeg binary."""

from __future__ import annotations

import shutil
import subprocess
import time

import numpy as np
import pytest

from backend.clipper import ClipError, RingBuffer

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


def moving_source():
    """A frame source that changes every call, like a live feed."""
    state = {"n": 0}

    def source():
        state["n"] += 1
        frame = np.zeros((180, 320, 3), np.uint8)
        frame[:, (state["n"] * 7) % 300 : (state["n"] * 7) % 300 + 20] = (40, 200, 240)
        return frame, state["n"], time.monotonic()

    return source


def wait_for(condition, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.1)
    return False


@pytest.fixture
def ring(tmp_path):
    buffer = RingBuffer(tmp_path / "buffer", tmp_path / "clips", fps=10, height=180, segment_seconds=1, clip_seconds=4)
    yield buffer
    buffer.stop()


@needs_ffmpeg
def test_clip_is_cut_from_the_buffer_with_thumbnail(ring, tmp_path):
    ring.start(moving_source())
    assert wait_for(lambda: ring.buffered_seconds() >= 3, 12), ring.status()
    assert ring.status()["running"]

    info = ring.save_clip("Mission Passed!", duration_sec=3)
    clip = tmp_path / "clips" / info["filename"]
    assert clip.exists() and clip.stat().st_size > 1000
    assert "mission-passed" in info["filename"] and info["filename"].endswith(".mp4")
    assert 1.5 <= info["duration"] <= 4.5
    assert info["thumb"] and (tmp_path / "clips" / info["thumb"]).stat().st_size > 0

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(clip)],
        capture_output=True, text=True,
    )
    assert probe.stdout.strip() == "h264", "clips play in any browser"

    second = ring.save_clip("Mission Passed!", duration_sec=3)
    assert second["filename"] != info["filename"], "two clips in the same second do not overwrite each other"


@needs_ffmpeg
def test_buffer_only_keeps_the_last_window(ring):
    ring.start(moving_source())
    assert wait_for(lambda: ring.buffered_seconds() >= ring.clip_seconds, 15), ring.status()
    time.sleep(2.5)
    assert ring.status()["segments"] <= ring.keep_segments + 1, "old segments are pruned, the disk does not fill up"
    assert ring.status()["buffered_seconds"] <= ring.clip_seconds


@needs_ffmpeg
def test_clip_before_the_buffer_has_anything_fails_politely(ring):
    with pytest.raises(ClipError):
        ring.save_clip("too early")
    ring.start(lambda: (None, 0, 0.0))  # a dead feed never produces a segment
    with pytest.raises(ClipError, match="still filling"):
        ring.save_clip("too early")


def test_missing_ffmpeg_turns_clips_off_instead_of_crashing(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    ring = RingBuffer(tmp_path / "buffer", tmp_path / "clips")
    assert not ring.available and "ffmpeg" in ring.status()["error"]
    ring.start(moving_source())  # must be a no-op
    with pytest.raises(ClipError, match="ffmpeg"):
        ring.save_clip("x")
    ring.stop()
