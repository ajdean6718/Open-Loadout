"""LiveAgent: the Gemini Live voice session (official google-genai SDK).

One long-lived bidirectional session carries:
- up:   16 kHz PCM16 microphone audio, 1 FPS JPEG frames, text commands, event injections
- down: 24 kHz PCM16 handler audio, transcripts of both sides, tool calls

Sessions are kept alive with context window compression, resumed with a
session handle when the server rotates the connection, and retried with a
fallback model when the primary model is not available to the API key.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import Any, Awaitable, Callable

from ..config import Settings
from .persona import SYSTEM_INSTRUCTION
from .tools import ToolRouter

log = logging.getLogger("overwatch.live")

Emit = Callable[[str, dict[str, Any]], Awaitable[None]]
AudioOut = Callable[[bytes], Awaitable[None]]
FrameSource = Callable[[], Awaitable[bytes | None]]

MIC_MIME = "audio/pcm;rate=16000"
INPUT_RATE, OUTPUT_RATE = 16000, 24000


def sdk_available() -> bool:
    try:
        from google import genai  # noqa: F401
    except ImportError:
        return False
    return True


def build_config(settings: Settings, model: str, tools: ToolRouter, handle: str | None = None) -> Any:
    """LiveConnectConfig for one model. Proactive video is only offered by gemini-4-live."""
    from google.genai import types

    config: dict[str, Any] = {
        "response_modalities": ["AUDIO"],
        "system_instruction": SYSTEM_INSTRUCTION,
        "tools": [{"function_declarations": tools.declarations()}],
        "input_audio_transcription": {},
        "output_audio_transcription": {},
        # Audio plus video fills the context in about two minutes without this.
        "context_window_compression": types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        "session_resumption": types.SessionResumptionConfig(handle=handle),
    }
    if settings.gemini_voice:
        config["speech_config"] = types.SpeechConfig(
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=settings.gemini_voice))
        )
    if model.startswith("gemini-4"):
        config["proactivity"] = types.ProactivityConfig(proactive_audio=True, proactive_video=bool(settings.proactive_video))
    return types.LiveConnectConfig(**config)


class LiveAgent:
    def __init__(
        self,
        settings: Settings,
        tools: ToolRouter,
        emit: Emit,
        audio_out: AudioOut,
        frame_source: FrameSource,
        connector: Callable[[str, Any], Any] | None = None,
    ):
        self.settings = settings
        self.tools = tools
        self._emit = emit
        self._audio_out = audio_out
        self._frame_source = frame_source
        self._connector = connector
        self._client: Any = None
        self._session: Any = None
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self._handle: str | None = None
        self._turn = 0
        self._said = ""
        self._heard = ""
        self._tool_tasks: set[asyncio.Task[None]] = set()
        self.state = "off"            # off | no_key | no_sdk | connecting | live | reconnecting | error
        self.model = settings.gemini_live_model
        self.error: str | None = None
        self.fallback_used = False
        self.mic_muted = False
        self.video_enabled = True
        self.connected_at: float | None = None
        self.frames_sent = 0
        self.tool_calls = 0

    # ------------------------------------------------------------ lifecycle
    @property
    def configured(self) -> bool:
        return bool(self.settings.gemini_api_key) or self._connector is not None

    @property
    def live(self) -> bool:
        return self.state == "live" and self._session is not None

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        if not self.configured:
            self.state = "no_key"
            return
        if self._connector is None and not sdk_available():
            self.state, self.error = "no_sdk", "google-genai is not installed"
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._run(), name="live-agent")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
        self._task, self._session = None, None
        self.state = "off" if self.configured else "no_key"

    async def restart(self) -> None:
        await self.stop()
        self._handle, self._client, self.fallback_used, self.error = None, None, False, None
        self.model = self.settings.gemini_live_model
        self.start()

    def _connect(self, model: str) -> Any:
        config = build_config(self.settings, model, self.tools, self._handle) if self._connector is None else {"model": model, "handle": self._handle}
        if self._connector is not None:
            return self._connector(model, config)
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.settings.gemini_api_key, http_options={"api_version": "v1beta"})
        return self._client.aio.live.connect(model=model, config=config)

    async def _run(self) -> None:
        backoff = 1.0
        models = [self.settings.gemini_live_model]
        if self.settings.gemini_live_fallback_model and self.settings.gemini_live_fallback_model not in models:
            models.append(self.settings.gemini_live_fallback_model)
        index = 0
        ever_connected = False
        while not self._stop.is_set():
            self.model = models[index]
            self.state = "reconnecting" if ever_connected else "connecting"
            await self._status()
            connected = False
            try:
                async with self._connect(self.model) as session:
                    connected = ever_connected = True
                    self._session = session
                    self.state, self.error, self.connected_at = "live", None, time.time()
                    self.fallback_used = index > 0
                    backoff = 1.0
                    log.info("Gemini Live connected on %s", self.model)
                    await self._status()
                    await self._serve(session)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - any failure means reconnect
                self.error = _short(exc)
                log.warning("Gemini Live session ended on %s: %s", self.model, self.error)
                if not connected and not ever_connected and index + 1 < len(models):
                    index += 1  # the primary model is not available to this key: try the documented fallback
                    self._handle = None
                    continue
                if not connected:
                    self.state = "error"
            finally:
                self._session = None
            if self._stop.is_set():
                break
            if self.state == "live":
                self.state = "reconnecting"
            await self._status()
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)

    async def _serve(self, session: Any) -> None:
        tasks = [
            asyncio.create_task(self._receive(session), name="live-receive"),
            asyncio.create_task(self._send_frames(session), name="live-frames"),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    # --------------------------------------------------------------- uplink
    async def _send_frames(self, session: Any) -> None:
        from_types = None
        interval = 1.0 / max(0.1, min(1.0, float(self.settings.agent_fps)))  # the API accepts at most 1 FPS
        while True:
            await asyncio.sleep(interval)
            if not self.video_enabled:
                continue
            jpeg = await self._frame_source()
            if not jpeg:
                continue
            if from_types is None:
                from_types = _types()
            await session.send_realtime_input(video=from_types.Blob(data=jpeg, mime_type="image/jpeg"))
            self.frames_sent += 1

    async def send_audio(self, pcm: bytes) -> None:
        """Microphone audio: 16 kHz mono PCM16."""
        if not self.live or self.mic_muted or not pcm:
            return
        try:
            await self._session.send_realtime_input(audio=_types().Blob(data=pcm, mime_type=MIC_MIME))
        except Exception as exc:  # noqa: BLE001 - the receive loop handles reconnects
            log.debug("audio send failed: %s", exc)

    async def end_audio(self) -> None:
        """Push-to-talk released: tell the server the audio stream paused."""
        if not self.live:
            return
        with contextlib.suppress(Exception):
            await self._session.send_realtime_input(audio_stream_end=True)

    async def send_text(self, text: str) -> bool:
        """A typed or spoken-to-text command from the player."""
        if not self.live:
            return False
        try:
            await self._session.send_realtime_input(text=text)
            return True
        except Exception as exc:  # noqa: BLE001
            log.warning("text send failed: %s", exc)
            return False

    async def inject(self, text: str, speak: bool) -> bool:
        """Push local context into the session.

        speak=True: an [EVENT ...] line the handler should say now.
        speak=False: a [STATE] fact added silently to the context.
        """
        if not self.live:
            return False
        try:
            if speak:
                await self._session.send_realtime_input(text=text)
                return True
            types = _types()
            try:
                await self._session.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part(text=text)]), turn_complete=False
                )
            except Exception:  # noqa: BLE001 - some models only take realtime input mid-session
                await self._session.send_realtime_input(text=text)
            return True
        except Exception as exc:  # noqa: BLE001
            log.warning("context injection failed: %s", exc)
            return False

    # ------------------------------------------------------------- downlink
    async def _receive(self, session: Any) -> None:
        while True:
            got_any = False
            async for message in session.receive():
                got_any = True
                if await self._handle_message(session, message):
                    return  # server asked us to reconnect
            if not got_any:
                await asyncio.sleep(0.05)  # receive() ends after each turn: go around again

    async def _handle_message(self, session: Any, message: Any) -> bool:
        update = getattr(message, "session_resumption_update", None)
        if update is not None and getattr(update, "resumable", False) and getattr(update, "new_handle", None):
            self._handle = update.new_handle

        if getattr(message, "go_away", None) is not None:
            log.info("Gemini Live asked to reconnect (time left: %s)", getattr(message.go_away, "time_left", "?"))
            return True

        tool_call = getattr(message, "tool_call", None)
        if tool_call is not None:
            for call in getattr(tool_call, "function_calls", None) or []:
                task = asyncio.create_task(self._answer_tool(session, call))
                self._tool_tasks.add(task)
                task.add_done_callback(self._tool_tasks.discard)

        content = getattr(message, "server_content", None)
        if content is None:
            return False
        if getattr(content, "interrupted", False):
            await self._emit("interrupted", {"turn": self._turn})
        heard = getattr(getattr(content, "input_transcription", None), "text", None)
        if heard:
            self._heard += heard
            await self._emit("transcript", {"role": "player", "turn": self._turn, "delta": heard, "text": self._heard, "final": False})
        turn = getattr(content, "model_turn", None)
        for part in getattr(turn, "parts", None) or []:
            blob = getattr(part, "inline_data", None)
            if blob is not None and getattr(blob, "data", None):
                await self._audio_out(blob.data)
        said = getattr(getattr(content, "output_transcription", None), "text", None)
        if said:
            if self._heard:  # the player's line is complete once the handler starts talking
                await self._emit("transcript", {"role": "player", "turn": self._turn, "text": self._heard.strip(), "final": True})
                self._heard = ""
            self._said += said
            await self._emit("transcript", {"role": "handler", "turn": self._turn, "delta": said, "text": self._said, "final": False})
        if getattr(content, "turn_complete", False):
            if self._heard:
                await self._emit("transcript", {"role": "player", "turn": self._turn, "text": self._heard.strip(), "final": True})
            if self._said:
                await self._emit("transcript", {"role": "handler", "turn": self._turn, "text": self._said.strip(), "final": True})
            self._heard, self._said = "", ""
            self._turn += 1
        return False

    async def _answer_tool(self, session: Any, call: Any) -> None:
        name = getattr(call, "name", "")
        args = dict(getattr(call, "args", None) or {})
        self.tool_calls += 1
        result = await self.tools.call(name, args)
        try:
            await session.send_tool_response(
                function_responses=[_types().FunctionResponse(id=getattr(call, "id", None), name=name, response=result)]
            )
        except Exception as exc:  # noqa: BLE001 - the session may have rotated while the tool ran
            log.warning("could not return result of %s: %s", name, exc)

    # --------------------------------------------------------------- status
    async def _status(self) -> None:
        with contextlib.suppress(Exception):
            await self._emit("agent", self.status())

    def status(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "mode": "cloud" if self.live else "local",
            "model": self.model,
            "configured": self.configured,
            "fallback_used": self.fallback_used,
            "error": self.error,
            "connected_at": self.connected_at,
            "proactive_video": bool(self.settings.proactive_video) and self.model.startswith("gemini-4"),
            "frames_sent": self.frames_sent,
            "tool_calls": self.tool_calls,
            "mic_muted": self.mic_muted,
        }


async def verify_key(settings: Settings, tools: ToolRouter) -> dict[str, Any]:
    """Open and close a Live session to prove the key and model work."""
    if not settings.gemini_api_key:
        return {"ok": False, "error": "No Gemini API key saved yet."}
    if not sdk_available():
        return {"ok": False, "error": "The google-genai package is not installed."}
    from google import genai

    client = genai.Client(api_key=settings.gemini_api_key, http_options={"api_version": "v1beta"})
    errors = []
    for model in dict.fromkeys([settings.gemini_live_model, settings.gemini_live_fallback_model]):
        if not model:
            continue
        try:
            async with asyncio.timeout(12):
                async with client.aio.live.connect(model=model, config=build_config(settings, model, tools)):
                    pass
            return {"ok": True, "model": model, "fallback": model != settings.gemini_live_model, "tried": errors}
        except Exception as exc:  # noqa: BLE001
            errors.append({"model": model, "error": _short(exc)})
    return {"ok": False, "error": errors[-1]["error"] if errors else "No model configured.", "tried": errors}


def _types() -> Any:
    from google.genai import types

    return types


def _short(exc: BaseException) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    return text if len(text) <= 220 else text[:217] + "..."
