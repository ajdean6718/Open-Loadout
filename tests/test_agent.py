"""Voice link: Gemini Live session config and the session loop, driven by a stand-in session."""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace as NS

import pytest

from backend.agent import SYSTEM_INSTRUCTION, LiveAgent, ToolRouter, build_config, persona, sdk_available

from .test_tools import FakeServices


class FakeSession:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.tool_responses: list = []
        self.inbox: asyncio.Queue = asyncio.Queue()

    async def send_realtime_input(self, **kwargs) -> None:
        self.sent.append(kwargs)

    async def send_client_content(self, **kwargs) -> None:
        self.sent.append({"client_content": kwargs})

    async def send_tool_response(self, function_responses) -> None:  # noqa: ANN001
        self.tool_responses.extend(function_responses)

    async def receive(self):
        yield await self.inbox.get()


class FakeGemini:
    """Hands out sessions the way client.aio.live.connect does."""

    def __init__(self, refuse: tuple[str, ...] = ()) -> None:
        self.refuse = refuse
        self.calls: list[tuple[str, dict]] = []
        self.sessions: list[FakeSession] = []

    def __call__(self, model: str, config: dict):
        self.calls.append((model, config))

        @contextlib.asynccontextmanager
        async def connection():
            if model in self.refuse:
                raise RuntimeError(f"404 model {model} is not found")
            session = FakeSession()
            self.sessions.append(session)
            yield session

        return connection()


class Harness:
    def __init__(self, kb, settings, gemini: FakeGemini | None) -> None:
        self.events: list[tuple[str, dict]] = []
        self.audio: list[bytes] = []
        self.services = FakeServices()
        self.tools = ToolRouter(kb, self.services)

        async def emit(kind, data):
            self.events.append((kind, data))

        async def audio_out(pcm):
            self.audio.append(pcm)

        async def frame():
            return b"\xff\xd8jpeg"

        self.agent = LiveAgent(settings, self.tools, emit, audio_out, frame, connector=gemini)

    async def until(self, condition, seconds: float = 4.0) -> None:
        for _ in range(int(seconds / 0.02)):
            if condition():
                return
            await asyncio.sleep(0.02)
        raise AssertionError("timed out waiting for the agent")


def test_live_config_matches_the_brief(kb, settings):
    if not sdk_available():
        pytest.skip("google-genai is not installed")
    tools = ToolRouter(kb, FakeServices())
    settings.gemini_voice = "Charon"
    config = build_config(settings, "gemini-4-live", tools, handle="resume-me")
    assert [str(m).split(".")[-1].upper() for m in config.response_modalities] == ["AUDIO"]
    assert config.proactivity.proactive_video is True and config.proactivity.proactive_audio is True
    assert config.session_resumption.handle == "resume-me"
    assert config.context_window_compression.sliding_window is not None
    assert config.input_audio_transcription is not None and config.output_audio_transcription is not None
    assert config.speech_config.voice_config.prebuilt_voice_config.voice_name == "Charon"
    declared = {d.name for tool in config.tools for d in tool.function_declarations}
    assert declared == set(tools.names) and len(declared) == 12

    fallback = build_config(settings, "gemini-3.8-live", tools)
    assert fallback.proactivity is None, "proactive video is a gemini-4-live feature"
    settings.proactive_video = False
    assert build_config(settings, "gemini-4-live", tools).proactivity.proactive_video is False


def test_defaults_name_the_right_models(settings):
    assert settings.gemini_live_model == "gemini-4-live"
    assert settings.gemini_live_fallback_model == "gemini-3.8-live"


def test_only_the_current_google_sdk_is_used():
    from pathlib import Path

    from backend.config import ROOT

    source = "\n".join(p.read_text() for p in (ROOT / "backend").rglob("*.py"))
    assert "google.generativeai" not in source and "import google.generativeai" not in source
    assert "from google import genai" in source
    assert "google-genai" in Path(ROOT / "requirements.txt").read_text()
    assert "google-generativeai" not in Path(ROOT / "requirements.txt").read_text()


def test_persona_rules():
    text = SYSTEM_INSTRUCTION.lower()
    assert "man in the chair" in text
    assert "spoil" in text and "[event" in text and "[state]" in text
    assert "heat on you" in persona.wanted_gained(2, {"face": False, "outfit": True, "weapon": False, "vehicle": True}).lower()
    assert "7,400" in persona.cash_warning(7400, "ATM four blocks ahead")
    line = persona.mission_prep({"mission_name": "Dock Job", "recommended_weapons": "SMG", "recommended_companion": "Lucia"})
    assert "SMG" in line and "Lucia" in line


def test_without_a_key_the_agent_stays_local(kb, settings):
    async def go():
        h = Harness(kb, settings, None)
        h.agent.start()
        assert h.agent.state == "no_key" and not h.agent.live
        assert await h.agent.send_text("hello") is False
        assert await h.agent.inject("[STATE] zone", speak=False) is False
        await h.agent.send_audio(b"\x00\x00")
        await h.agent.stop()
        return h.agent.status()

    status = asyncio.run(go())
    assert status["mode"] == "local" and status["state"] == "no_key"


def test_session_round_trip_text_audio_tools_and_transcripts(kb, settings):
    async def go():
        gemini = FakeGemini()
        h = Harness(kb, settings, gemini)
        h.agent.start()
        await h.until(lambda: h.agent.live)
        session = gemini.sessions[0]
        assert gemini.calls[0][0] == "gemini-4-live"

        # Player input: typed text, microphone audio, push-to-talk release.
        assert await h.agent.send_text("what do they have on me")
        await h.agent.send_audio(b"\x01\x02" * 160)
        await h.agent.end_audio()
        assert session.sent[0] == {"text": "what do they have on me"}
        assert session.sent[1]["audio"].mime_type == "audio/pcm;rate=16000"
        assert session.sent[2] == {"audio_stream_end": True}

        # Local events: spoken ones go in as realtime text, silent state as context.
        assert await h.agent.inject("[EVENT priority] Heat on you.", speak=True)
        assert await h.agent.inject("[STATE] zone: Little Cuba", speak=False)
        assert session.sent[3] == {"text": "[EVENT priority] Heat on you."}
        assert session.sent[4]["client_content"]["turn_complete"] is False

        # A muted mic sends nothing.
        h.agent.mic_muted = True
        before = len(session.sent)
        await h.agent.send_audio(b"\x01\x02" * 160)
        assert len(session.sent) == before
        h.agent.mic_muted = False

        # The model calls a tool, speaks, and finishes its turn.
        await session.inbox.put(NS(tool_call=NS(function_calls=[NS(id="call-1", name="update_criminal_profile", args={"vehicle_identified": True})])))
        await h.until(lambda: session.tool_responses)
        response = session.tool_responses[0]
        assert response.id == "call-1" and response.name == "update_criminal_profile" and response.response["ok"]
        assert kb.get_profile()["id_flags"]["vehicle"]

        await session.inbox.put(NS(server_content=NS(input_transcription=NS(text="they got my plate"))))
        await session.inbox.put(NS(server_content=NS(
            model_turn=NS(parts=[NS(inline_data=NS(data=b"\x10\x20" * 240))]),
            output_transcription=NS(text="Logged. Swap cars."),
        )))
        await session.inbox.put(NS(server_content=NS(turn_complete=True)))
        await h.until(lambda: any(k == "transcript" and d["role"] == "handler" and d["final"] for k, d in h.events))
        assert h.audio == [b"\x10\x20" * 240]
        finals = [(d["role"], d["text"]) for k, d in h.events if k == "transcript" and d["final"]]
        assert finals == [("player", "they got my plate"), ("handler", "Logged. Swap cars.")]

        await session.inbox.put(NS(server_content=NS(interrupted=True)))
        await h.until(lambda: any(k == "interrupted" for k, _ in h.events))

        # Video frames flow at no more than one per second.
        await h.until(lambda: any("video" in s for s in session.sent), 3.0)
        frames = [s for s in session.sent if "video" in s]
        assert frames[0]["video"].mime_type == "image/jpeg" and len(frames) <= 3

        status = h.agent.status()
        await h.agent.stop()
        return status

    status = asyncio.run(go())
    assert status["state"] == "live" and status["mode"] == "cloud" and status["tool_calls"] == 1
    assert status["proactive_video"] and not status["fallback_used"]


def test_falls_back_to_the_documented_model_when_the_primary_is_unavailable(kb, settings):
    async def go():
        gemini = FakeGemini(refuse=("gemini-4-live",))
        h = Harness(kb, settings, gemini)
        h.agent.start()
        await h.until(lambda: h.agent.live)
        status = h.agent.status()
        await h.agent.stop()
        return [m for m, _ in gemini.calls], status

    models, status = asyncio.run(go())
    assert models == ["gemini-4-live", "gemini-3.8-live"]
    assert status["fallback_used"] and status["model"] == "gemini-3.8-live" and not status["proactive_video"]


def test_reconnects_with_the_resumption_handle_after_go_away(kb, settings):
    async def go():
        gemini = FakeGemini()
        h = Harness(kb, settings, gemini)
        h.agent.start()
        await h.until(lambda: h.agent.live)
        first = gemini.sessions[0]
        await first.inbox.put(NS(session_resumption_update=NS(resumable=True, new_handle="handle-42")))
        await first.inbox.put(NS(go_away=NS(time_left="5s")))
        await h.until(lambda: len(gemini.sessions) == 2 and h.agent.live, 5.0)
        await h.agent.stop()
        return gemini.calls

    calls = asyncio.run(go())
    assert calls[1][0] == "gemini-4-live", "a dropped session reconnects on the same model"
    assert calls[1][1]["handle"] == "handle-42"


def test_gives_up_quietly_when_every_model_is_refused(kb, settings):
    async def go():
        gemini = FakeGemini(refuse=("gemini-4-live", "gemini-3.8-live"))
        h = Harness(kb, settings, gemini)
        h.agent.start()
        await h.until(lambda: h.agent.state == "error")
        status = h.agent.status()
        await h.agent.stop()
        return status

    status = asyncio.run(go())
    assert status["mode"] == "local" and "not found" in status["error"]
