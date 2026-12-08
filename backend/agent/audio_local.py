"""Optional audio on the Mac itself: its microphone in, its speakers out.

Uses the sounddevice package (see requirements-macos.txt). When the package or
a device is missing the app carries on with browser audio only.
"""

from __future__ import annotations

import asyncio
import logging
import queue
from typing import Any, Awaitable, Callable

log = logging.getLogger("overwatch.audio")

IN_RATE, OUT_RATE = 16000, 24000
BLOCK = 1600  # 100 ms of microphone audio per chunk


def available() -> tuple[bool, str]:
    try:
        import sounddevice  # noqa: F401
    except Exception as exc:  # noqa: BLE001 - ImportError or a missing PortAudio library
        return False, f"sounddevice is not available ({exc.__class__.__name__})"
    return True, ""


def list_devices() -> list[dict[str, Any]]:
    ok, _ = available()
    if not ok:
        return []
    import sounddevice as sd

    return [
        {"index": i, "name": d["name"], "inputs": d["max_input_channels"], "outputs": d["max_output_channels"]}
        for i, d in enumerate(sd.query_devices())
    ]


class LocalAudio:
    """Microphone capture and speaker playback on the host machine."""

    def __init__(self, on_mic: Callable[[bytes], Awaitable[None]]):
        self._on_mic = on_mic
        self._loop: asyncio.AbstractEventLoop | None = None
        self._in: Any = None
        self._out: Any = None
        self._play: queue.Queue[bytes] = queue.Queue(maxsize=400)
        self._pending = b""
        self.error: str | None = None
        self.running = False

    def start(self) -> bool:
        ok, reason = available()
        if not ok:
            self.error = reason
            return False
        import sounddevice as sd

        self._loop = asyncio.get_running_loop()
        try:
            self._in = sd.RawInputStream(samplerate=IN_RATE, channels=1, dtype="int16", blocksize=BLOCK, callback=self._mic_callback)
            self._out = sd.RawOutputStream(samplerate=OUT_RATE, channels=1, dtype="int16", blocksize=2400, callback=self._speaker_callback)
            self._in.start()
            self._out.start()
        except Exception as exc:  # noqa: BLE001 - no device, no permission
            self.error = str(exc)
            self.stop()
            return False
        self.running, self.error = True, None
        log.info("Local audio on: Mac microphone and speakers")
        return True

    def stop(self) -> None:
        for stream in (self._in, self._out):
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:  # noqa: BLE001
                    pass
        self._in = self._out = None
        self.running = False

    def _mic_callback(self, indata: Any, frames: int, time_info: Any, status: Any) -> None:
        if self._loop is not None and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self._on_mic(bytes(indata)), self._loop)

    def _speaker_callback(self, outdata: Any, frames: int, time_info: Any, status: Any) -> None:
        need = frames * 2
        while len(self._pending) < need:
            try:
                self._pending += self._play.get_nowait()
            except queue.Empty:
                break
        chunk, self._pending = self._pending[:need], self._pending[need:]
        outdata[: len(chunk)] = chunk
        if len(chunk) < need:
            outdata[len(chunk):] = b"\x00" * (need - len(chunk))

    def play(self, pcm: bytes) -> None:
        """Queue 24 kHz PCM16 from the handler for the speakers."""
        if not self.running:
            return
        try:
            self._play.put_nowait(pcm)
        except queue.Full:
            pass  # drop audio rather than fall behind

    def flush(self) -> None:
        """The handler was interrupted: stop what is still queued."""
        self._pending = b""
        while True:
            try:
                self._play.get_nowait()
            except queue.Empty:
                return

    def status(self) -> dict[str, Any]:
        return {"running": self.running, "error": self.error}
