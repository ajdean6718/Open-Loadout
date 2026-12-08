"""Rolling ffmpeg ring buffer.

One long-lived ffmpeg process encodes the live feed into short MPEG-TS
segments in /tmp/overwatch_buffer. Old segments are pruned, so the buffer
always holds a little over the last 60 seconds and disk use stays capped.
Saving a clip is a stream copy of the newest segments, so it is near instant
and costs no re-encode.
"""

from __future__ import annotations

import logging
import math
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

log = logging.getLogger("overwatch.clipper")

FrameSource = Callable[[], tuple[np.ndarray | None, int, float]]


class ClipError(RuntimeError):
    pass


def _has_encoder(ffmpeg: str, name: str) -> bool:
    try:
        out = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=8).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return name in out


class RingBuffer:
    def __init__(
        self,
        buffer_dir: Path,
        clips_dir: Path,
        fps: int = 15,
        height: int = 720,
        segment_seconds: int = 4,
        clip_seconds: int = 60,
        ffmpeg: str | None = None,
    ):
        self.buffer_dir = Path(buffer_dir)
        self.clips_dir = Path(clips_dir)
        self.fps = max(1, int(fps))
        self.height = int(height) // 2 * 2
        self.segment_seconds = max(1, int(segment_seconds))
        self.clip_seconds = int(clip_seconds)
        self.ffmpeg = ffmpeg or shutil.which("ffmpeg")
        self.ffprobe = shutil.which("ffprobe")
        self._proc: subprocess.Popen[bytes] | None = None
        self._size: tuple[int, int] | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._files_lock = threading.Lock()
        self._source: FrameSource | None = None
        self._frames_written = 0
        self._encoder = "libx264"
        self.error: str | None = None if self.ffmpeg else "ffmpeg is not installed"

    # ------------------------------------------------------------ lifecycle
    @property
    def available(self) -> bool:
        return self.ffmpeg is not None

    @property
    def keep_segments(self) -> int:
        return math.ceil(self.clip_seconds / self.segment_seconds) + 2

    def start(self, source: FrameSource) -> None:
        if not self.available or self._thread is not None:
            return
        if sys.platform == "darwin" and _has_encoder(self.ffmpeg, "h264_videotoolbox"):  # type: ignore[arg-type]
            self._encoder = "h264_videotoolbox"  # hardware encode on Apple Silicon
        self._source = source
        self.clips_dir.mkdir(parents=True, exist_ok=True)
        self._reset_dir()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="ring-buffer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None
        self._close_proc()

    def _reset_dir(self) -> None:
        self.buffer_dir.mkdir(parents=True, exist_ok=True)
        for old in self.buffer_dir.glob("seg_*.ts"):
            old.unlink(missing_ok=True)

    def _open_proc(self, width: int, height: int) -> None:
        self._close_proc()
        self._reset_dir()
        gop = self.fps * self.segment_seconds
        if self._encoder == "h264_videotoolbox":
            codec = ["-c:v", "h264_videotoolbox", "-b:v", "5M", "-realtime", "1", "-allow_sw", "1"]
        else:
            codec = ["-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-crf", "26"]
        cmd = [
            self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}", "-r", str(self.fps), "-i", "pipe:0",
            "-an", *codec, "-pix_fmt", "yuv420p",
            "-g", str(gop), "-keyint_min", str(gop), "-sc_threshold", "0",
            "-force_key_frames", f"expr:gte(t,n_forced*{self.segment_seconds})",
            "-f", "segment", "-segment_time", str(self.segment_seconds), "-segment_format", "mpegts",
            "-reset_timestamps", "1", str(self.buffer_dir / "seg_%08d.ts"),
        ]
        self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)  # type: ignore[arg-type]
        self._size = (width, height)
        self.error = None

    def _close_proc(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
            proc.wait(timeout=5)
        except (OSError, subprocess.SubprocessError):
            proc.kill()

    # --------------------------------------------------------------- writer
    def _run(self) -> None:
        interval = 1.0 / self.fps
        next_at = time.monotonic()
        last_prune = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if now < next_at:
                time.sleep(min(next_at - now, 0.05))
                continue
            next_at = max(next_at + interval, now - 0.25)  # never try to "catch up" a long stall
            frame, _seq, ts = self._source() if self._source else (None, 0, 0.0)
            if frame is None or now - ts > 3.0:
                continue  # feed is down: stop recording until it returns
            h, w = frame.shape[:2]
            out_h = min(self.height, h // 2 * 2)
            out_w = int(round(w * out_h / h)) // 2 * 2
            if self._proc is None or self._proc.poll() is not None or self._size != (out_w, out_h):
                if self._proc is not None and self._proc.poll() is not None:
                    stderr = self._proc.stderr.read().decode("utf-8", "replace")[-300:] if self._proc.stderr else ""
                    self.error = f"ffmpeg stopped: {stderr.strip() or 'unknown error'}"
                    log.warning(self.error)
                    time.sleep(1.0)
                try:
                    self._open_proc(out_w, out_h)
                except OSError as exc:
                    self.error = f"could not start ffmpeg: {exc}"
                    time.sleep(2.0)
                    continue
            if (w, h) != (out_w, out_h):
                frame = cv2.resize(frame, (out_w, out_h), interpolation=cv2.INTER_AREA)
            try:
                self._proc.stdin.write(frame.tobytes())  # type: ignore[union-attr]
                self._frames_written += 1
            except (BrokenPipeError, OSError, ValueError):
                continue
            if now - last_prune > self.segment_seconds:
                last_prune = now
                self._prune()

    def _segments(self) -> list[Path]:
        return sorted(self.buffer_dir.glob("seg_*.ts"))

    def _prune(self) -> None:
        if not self._files_lock.acquire(blocking=False):
            return  # a clip is being cut right now
        try:
            for old in self._segments()[: -self.keep_segments]:
                old.unlink(missing_ok=True)
        finally:
            self._files_lock.release()

    # ---------------------------------------------------------------- clips
    def buffered_seconds(self) -> float:
        return max(0, len(self._segments()) - 1) * self.segment_seconds

    def save_clip(self, reason: str, duration_sec: int = 60) -> dict[str, Any]:
        """Copy the newest segments into an MP4 in the clips folder. Blocking: call from a thread."""
        if not self.available:
            raise ClipError("ffmpeg is not installed, so clips are off")
        if self._thread is None:
            raise ClipError("the clip buffer is not running")
        wanted = max(1, math.ceil(duration_sec / self.segment_seconds))
        deadline = time.monotonic() + self.segment_seconds + 2
        while True:
            complete = self._segments()[:-1]  # the newest file is still being written
            if complete or time.monotonic() > deadline:
                break
            time.sleep(0.25)
        if not complete:
            raise ClipError("the clip buffer is still filling, try again in a few seconds")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        safe_reason = "".join(c if c.isalnum() else "-" for c in reason.lower()).strip("-")[:32] or "clip"
        base = f"{stamp}_{safe_reason}"
        out = self.clips_dir / f"{base}.mp4"
        n = 1
        while out.exists():
            n += 1
            out = self.clips_dir / f"{base}-{n}.mp4"
        listing = self.buffer_dir / f"concat_{out.stem}.txt"
        with self._files_lock:
            chosen = [s for s in self._segments()[:-1][-wanted:] if s.exists() and s.stat().st_size > 0]
            listing.write_text("".join(f"file '{s.as_posix()}'\n" for s in chosen))
            try:
                result = subprocess.run(
                    [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                     "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(out)],
                    capture_output=True, timeout=60,
                )  # type: ignore[arg-type]
            finally:
                listing.unlink(missing_ok=True)
        if result.returncode != 0 or not out.exists() or out.stat().st_size == 0:
            out.unlink(missing_ok=True)
            raise ClipError(f"ffmpeg could not write the clip: {result.stderr.decode('utf-8', 'replace')[-200:]}")
        duration = self._probe_duration(out) or len(chosen) * self.segment_seconds
        thumb = self._thumbnail(out, duration)
        return {"filename": out.name, "thumb": thumb, "duration": round(duration, 1)}

    def _probe_duration(self, path: Path) -> float | None:
        if not self.ffprobe:
            return None
        try:
            out = subprocess.run(
                [self.ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                capture_output=True, text=True, timeout=10,
            ).stdout.strip()
            return float(out)
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def _thumbnail(self, clip: Path, duration: float) -> str | None:
        thumb = clip.with_suffix(".jpg")
        seek = max(0.0, duration - 2.0)  # the moment just before the save is usually the highlight
        try:
            subprocess.run(
                [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{seek:.2f}", "-i", str(clip),
                 "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", str(thumb)],
                capture_output=True, timeout=20,
            )  # type: ignore[arg-type]
        except (OSError, subprocess.SubprocessError):
            return None
        return thumb.name if thumb.exists() and thumb.stat().st_size > 0 else None

    def status(self) -> dict[str, Any]:
        segments = self._segments()
        return {
            "available": self.available,
            "running": self._thread is not None and self._proc is not None and self._proc.poll() is None,
            "encoder": self._encoder,
            "buffered_seconds": min(self.clip_seconds, self.buffered_seconds()),
            "clip_seconds": self.clip_seconds,
            "segments": len(segments),
            "disk_mb": round(sum(s.stat().st_size for s in segments if s.exists()) / 1e6, 1),
            "error": self.error,
        }
