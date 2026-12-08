"""Overwatch runtime: the one object that owns every moving part.

Loop, three times a second:
  1. take the newest frame and read the HUD locally (no cloud tokens)
  2. turn changes into events: heat, zone, cash, banners
  3. hand events to the CommsDirector, which decides when the handler speaks
  4. keep the room lights and the second-screen HUD in step
"""

from __future__ import annotations

import asyncio
import contextlib
import difflib
import itertools
import logging
import re
import time
from collections import deque
from typing import Any

import cv2

from . import __version__
from .agent import ADVISORY, OFFER, PRIORITY, Callout, CommsDirector, LiveAgent, LocalHandler, ToolRouter, persona
from .agent.audio_local import LocalAudio
from .clipper import ClipError, RingBuffer
from .config import Settings, load_rois, reset_rois, save_rois
from .hub import Hub
from .ingest import FrameGrabber, IngestError, ReplayIngest, build_ingest, start_grabber
from .ingest.synthetic import make_synthetic_map
from .kb import TRACKED, KnowledgeBase, open_kb
from .smarthome import LightsController
from .vision import HudWatcher, MinimapLocator, Observation, ZoneResolver, get_engine, relative_callout

log = logging.getLogger("overwatch")

OFFER_RADIUS = 300.0        # map units: how close an unchecked item must be to be offered
OFFER_DROP_RADIUS = 450.0   # an offer still waiting is dropped once you are this far away
AUTO_CLIP_DELAY = 4.0       # seconds after an event before the clip is cut, to keep the aftermath
AUTO_CLIP_COOLDOWN = 30.0
AUTO_CLIP_KEEP = 40         # oldest automatic clips beyond this are pruned
BANNER_CATEGORY = {"collectible": ("collectible_card", "hidden_package"), "wildlife": ("wildlife",), "stunt_jump": ("stunt_jump",)}
TONE = {PRIORITY: "crimson", ADVISORY: "amber", OFFER: "info"}


class Overwatch:
    def __init__(self, settings: Settings, hub: Hub | None = None):
        self.settings = settings
        self.hub = hub or Hub()
        self.kb: KnowledgeBase = open_kb(settings.db_path)
        self.rois = load_rois(settings)
        self.director = CommsDirector()
        self.director.refresher = self._refresh_callout
        self.tools = ToolRouter(self.kb, self, settings.world_units_per_block)
        self.local = LocalHandler(self.tools)
        self.agent = LiveAgent(settings, self.tools, self._agent_event, self._agent_audio, self.agent_frame)
        self.lights = LightsController(settings, notify=self.hub.broadcast)
        self.ring = self._make_ring()
        self.local_audio = LocalAudio(self.agent.send_audio)
        self.grabber: FrameGrabber | None = None
        self.watcher: HudWatcher | None = None
        self.obs = Observation()
        self.fallback_reason: str | None = None
        self.map_kind = "none"                 # none | user | synthetic
        self.toggles = {"mic_muted": False, "proactive": True, "lights_sync": True, "lights_frozen": False}
        self.transcript: deque[dict[str, Any]] = deque(maxlen=80)
        self.events: deque[dict[str, Any]] = deque(maxlen=60)
        self._ids = itertools.count(1)
        self._tasks: list[asyncio.Task[Any]] = []
        self._video_lock = asyncio.Lock()
        self._running = False
        self._last_seq = -1
        self._prev: dict[str, Any] = {"wanted": 0, "zone": "", "paused": False, "hud_cash": None}
        self._episode = 0
        self._last_proximity = 0.0
        self._last_auto_clip = -1e9
        self._slow: dict[str, Any] = {}
        self._slow_at = 0.0
        self._dirty = True
        self._last_state_json = ""
        self._last_state_at = 0.0
        self._reply: dict[str, Any] | None = None
        self._cloud_entries: dict[tuple[str, int], dict[str, Any]] = {}

    def _make_ring(self) -> RingBuffer:
        s = self.settings
        return RingBuffer(s.buffer_dir, s.clips_dir, s.buffer_fps, s.buffer_height, s.segment_seconds, s.clip_seconds)

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        self.hub.bind(asyncio.get_running_loop())
        self._running = True
        await self._start_video()
        self.agent.start()
        if self.settings.local_audio:
            self.local_audio.start()
        self._tasks = [asyncio.create_task(self._loop(), name="overwatch-loop")]

    async def stop(self) -> None:
        self._running = False
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []
        await self.agent.stop()
        self.local_audio.stop()
        await asyncio.to_thread(self._stop_video)
        with contextlib.suppress(Exception):
            await self.lights.close()
        self.kb.close()

    # ---------------------------------------------------------------- video
    async def _start_video(self) -> None:
        async with self._video_lock:
            await asyncio.to_thread(self._open_video)
        asyncio.create_task(self._load_map(), name="load-map")

    def _open_video(self) -> None:
        self.grabber, self.fallback_reason = start_grabber(self.settings, self.rois["rois"])
        self.watcher = HudWatcher(self.rois, get_engine(self.settings.ocr_engine), ZoneResolver(self.kb.zone_names()))
        self.obs = self.watcher.obs
        self._last_seq = -1
        if self.settings.buffer_enabled:
            self.ring.start(self.grabber.latest)
        if self.fallback_reason:
            self._log_event("system", f"Video source '{self.settings.video_source}' is not available ({self.fallback_reason}). Running on replay test frames.", "amber")

    def _stop_video(self) -> None:
        self.ring.stop()
        if self.grabber:
            self.grabber.stop()
        self.grabber = None

    async def _load_map(self) -> None:
        """Stage 2 GPS needs a reference map. Without one the app stays on zone OCR."""
        locator, kind = None, "none"
        try:
            locator = await asyncio.to_thread(MinimapLocator.from_file, self.settings.resolved_map_path)
            if locator is not None:
                kind = "user"
            elif self.synthetic:
                locator = await asyncio.to_thread(lambda: MinimapLocator(make_synthetic_map(), "built-in test map"))
                kind = "synthetic"
        except Exception as exc:  # noqa: BLE001 - GPS is optional
            log.warning("Minimap GPS is off: %s", exc)
        self.map_kind = kind
        if self.watcher:
            self.watcher.set_locator(locator)
        self._dirty = True

    @property
    def ingest(self) -> Any:
        return self.grabber.ingest if self.grabber else None

    @property
    def synthetic(self) -> bool:
        return isinstance(self.ingest, ReplayIngest) and self.ingest.synthetic

    async def set_source(self, values: dict[str, Any]) -> dict[str, Any]:
        """Switch video source from the Settings drawer and restart the pipeline."""
        allowed = {"video_source", "capture_device_index", "capture_width", "capture_height", "chiaki_window_title", "replay_file"}
        self.settings.apply({k: v for k, v in values.items() if k in allowed})
        async with self._video_lock:
            await asyncio.to_thread(self._stop_video)
            self.ring = self._make_ring()
            await asyncio.to_thread(self._open_video)
        asyncio.create_task(self._load_map(), name="load-map")
        self._dirty = True
        return self.feed_status()

    def probe_source(self, source: str) -> dict[str, Any]:
        """Try to open a source without switching to it."""
        ingest = build_ingest(self.settings, self.rois["rois"], source)
        try:
            ingest.open()
            frame = ingest.read()
            ok = frame is not None
            return {"ok": ok, "source": source, "error": None if ok else "The source opened but sent no picture."}
        except IngestError as exc:
            return {"ok": False, "source": source, "error": str(exc)}
        finally:
            with contextlib.suppress(Exception):
                ingest.close()

    def feed_status(self) -> dict[str, Any]:
        status = self.grabber.status() if self.grabber else {"alive": False, "source": "none"}
        return {**status, "configured": self.settings.video_source, "fallback_reason": self.fallback_reason}

    def frame_jpeg(self, width: int = 960, quality: int = 72) -> bytes | None:
        frame = self.grabber.latest()[0] if self.grabber else None
        if frame is None:
            return None
        h, w = frame.shape[:2]
        if w > width:
            frame = cv2.resize(frame, (width, int(h * width / w)), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
        return buf.tobytes() if ok else None

    async def agent_frame(self) -> bytes | None:
        """One frame for the voice model: at most 1024 px wide."""
        if not self.grabber or not self.grabber.alive:
            return None
        return await asyncio.to_thread(self.frame_jpeg, min(1024, int(self.settings.agent_frame_width)), 68)

    # ----------------------------------------------------------------- ROIs
    def set_rois(self, rois: dict[str, Any] | None) -> dict[str, Any]:
        self.rois = reset_rois(self.settings) if rois is None else save_rois(self.settings, rois)
        if self.watcher:
            self.watcher.set_rois(self.rois)
        if isinstance(self.ingest, ReplayIngest):
            self.ingest.set_rois(self.rois["rois"])
        return self.rois

    def set_mock_scene(self, changes: dict[str, Any] | None) -> dict[str, Any]:
        """Mock mode: hold a HUD state by hand, or None to go back to the demo loop."""
        if not self.synthetic:
            return {"ok": False, "error": "Mock controls only work on synthetic replay frames."}
        scene = self.ingest.director.set_manual(changes, base=self.ingest.current_scene())
        return {"ok": True, "manual": scene is not None, "scene": scene.to_dict() if scene else None}

    # ------------------------------------------------------------ main loop
    async def _loop(self) -> None:
        interval = 1.0 / max(1.0, min(4.0, float(self.settings.vision_fps)))
        while self._running:
            started = time.monotonic()
            try:
                await self._step()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - one bad frame must not stop the co-pilot
                log.exception("Loop step failed")
            await asyncio.sleep(max(0.02, interval - (time.monotonic() - started)))

    async def _step(self) -> None:
        grabber, watcher = self.grabber, self.watcher
        alive = bool(grabber and grabber.alive)
        if grabber and watcher and alive and not self._video_lock.locked():
            frame, seq, _ts = grabber.latest()
            if frame is not None and seq != self._last_seq:
                self._last_seq = seq
                self.obs = await asyncio.to_thread(watcher.analyze, frame)
                await self._react(self.obs)
        obs = self.obs
        released, _expired = self.director.tick(obs.wanted_level if alive else 0, obs.paused and alive, obs.zone)
        for callout in released:
            await self._deliver(callout)
        if self._reply and time.monotonic() - self._reply["mono"] > 20:
            self._reply = None
        await self.lights.update(alive, obs.paused, obs.wanted_level)
        await self._broadcast_state()

    # --------------------------------------------------------------- events
    async def _react(self, obs: Observation) -> None:
        prev = self._prev
        profile = None

        # Heat ---------------------------------------------------------------
        if obs.wanted_level != prev["wanted"]:
            profile = self.kb.update_profile(wanted_level=obs.wanted_level)
            flags = profile["id_flags"]
            if prev["wanted"] == 0:
                self._episode += 1
                self.director.submit("wanted", PRIORITY, persona.wanted_gained(obs.wanted_level, flags), f"wanted-{self._episode}", zone=obs.zone, ttl=30)
            if obs.wanted_level >= 4 > prev["wanted"] and prev["wanted"] > 0:
                self.director.submit("wanted", PRIORITY, persona.wanted_high(obs.wanted_level), f"wanted-high-{self._episode}", zone=obs.zone, ttl=30)
            if obs.wanted_level == 0:
                self.director.submit("clean", ADVISORY, persona.wanted_cleared(flags), f"clean-{self._episode}", zone=obs.zone, ttl=60)
            await self._context(f"Wanted level is now {obs.wanted_level}.")
            prev["wanted"] = obs.wanted_level
            self._dirty = True

        # Location -----------------------------------------------------------
        if obs.zone and obs.zone != prev["zone"]:
            prev["zone"] = obs.zone
            self._dirty = True
            await self._context(f"Player entered {obs.zone}{', ' + obs.region if obs.region else ''}.")
            counts: dict[str, int] = {}
            for item in self.kb.nearby(zone=obs.zone, categories=TRACKED, limit=200):
                counts[item["category"]] = counts.get(item["category"], 0) + 1
            if counts:
                self.director.submit("zone", OFFER, persona.zone_offer(obs.zone, counts), f"zone-{obs.zone}", zone=obs.zone, ttl=120, zone_bound=True, repeat_after=1800)

        now = time.monotonic()
        if obs.position_source == "gps" and obs.wanted_level == 0 and now - self._last_proximity >= 3.0:
            self._last_proximity = now
            self._offer_nearest(obs)

        # Cash ---------------------------------------------------------------
        if obs.cash is not None and obs.cash != prev["hud_cash"]:
            prev["hud_cash"] = obs.cash
            profile = self.kb.update_profile(unbanked_cash=obs.cash)
            self._dirty = True
            await self.hub.broadcast("profile", profile)
        self._check_cash(profile or self.kb.get_profile(), obs)

        if obs.paused != prev["paused"]:
            prev["paused"] = obs.paused
            self._dirty = True

        # Banners ------------------------------------------------------------
        if obs.banner_event:
            await self._on_banner(obs.banner_event, obs.banner_text, obs)
        if obs.banner_other:
            await self._on_mission_title(obs.banner_other, obs)

    def _check_cash(self, profile: dict[str, Any], obs: Observation) -> None:
        if profile["cash_over_threshold"]:
            if self.director.seen("cash-over"):
                return
            hint = ""
            atms = self.kb.nearby(zone=obs.zone or None, x=obs.x, y=obs.y, radius=700, categories=["atm"], include_found=True, limit=1)
            if atms:
                atm = atms[0]
                if obs.position_source == "gps" and atm.get("x") is not None:
                    hint = relative_callout(obs.x, obs.y, obs.heading, atm["x"], atm["y"], self.settings.world_units_per_block)["phrase"]
                elif atm.get("zone"):
                    hint = f"in {atm['zone']}"
            self.director.submit("cash", ADVISORY, persona.cash_warning(profile["unbanked_cash"], hint), "cash-over", zone=obs.zone, ttl=300)
        else:
            self.director.rearm("cash-over")

    def _offer_nearest(self, obs: Observation) -> None:
        if self.director.has_held("collectible"):
            return
        for item in self.kb.nearby(x=obs.x, y=obs.y, radius=OFFER_RADIUS, categories=TRACKED, limit=4):
            if item.get("distance") is None or item["distance"] > OFFER_RADIUS:
                continue
            phrase = relative_callout(obs.x, obs.y, obs.heading, item["x"], item["y"], self.settings.world_units_per_block)["phrase"]
            made = self.director.submit(
                "collectible", OFFER, persona.item_offer(item, phrase), f"item-{item['id']}",
                zone=obs.zone, item_id=item["id"], ttl=120, zone_bound=False, live=True,
            )
            if made:
                return

    def _refresh_callout(self, callout: Callout) -> str | None:
        """Rebuild a position-based offer at the moment it is spoken, or drop it if it went stale."""
        item = self.kb.get_item(callout.item_id) if callout.item_id else None
        obs = self.obs
        if item is None or item["found"]:
            return None
        if obs.x is None or item.get("x") is None:
            return callout.text
        call = relative_callout(obs.x, obs.y, obs.heading, item["x"], item["y"], self.settings.world_units_per_block)
        if call["distance"] > OFFER_DROP_RADIUS:
            return None
        return persona.item_offer(item, call["phrase"])

    async def _on_banner(self, event: str, text: str, obs: Observation) -> None:
        if event == "mission_passed":
            await self.lights.flash("mission_passed")
            self._log_event("mission", "Mission passed.", "emerald")
            await self._context("The mission passed banner is on screen.")
        elif event in ("wasted", "busted"):
            self._log_event("system", f"{event.capitalize()}.", "crimson")
            await self._context(f"The {event} banner is on screen.")
        elif event in BANNER_CATEGORY:
            await self._auto_check(event, text, obs)
        if event in {e.strip() for e in str(self.settings.auto_clip_events).split(",") if e.strip()}:
            now = time.monotonic()
            if now - self._last_auto_clip >= AUTO_CLIP_COOLDOWN:
                self._last_auto_clip = now
                asyncio.create_task(self._auto_clip(event), name="auto-clip")

    async def _auto_check(self, event: str, text: str, obs: Observation) -> None:
        """A collectible banner appeared: tick the matching tracker entry without being asked."""
        categories = BANNER_CATEGORY[event]
        item = self.kb.match_item_by_name(text, zone=obs.zone or None) or self.kb.match_item_by_name(text)
        if item is None and obs.position_source == "gps":
            close = [i for i in self.kb.nearby(x=obs.x, y=obs.y, radius=150, categories=categories, limit=2) if (i.get("distance") or 1e9) <= 150]
            item = close[0] if len(close) == 1 else None
        if item is None and self.director.last_offer_item:
            offered = self.kb.get_item(self.director.last_offer_item)
            if offered and not offered["found"] and offered["category"] in categories:
                item = offered
        if item is None:
            self._log_event("tracker", "A pickup banner showed, but I could not match it. Check it off by hand in the tracker.", "amber")
            return
        done = self.kb.set_found(item["id"], True)
        self.director.resolve_item(item["id"])
        stats = self.kb.stats()
        self._dirty = True
        await self.hub.broadcast("item", {"item": done, "stats": stats})
        self._log_event("tracker", f"Checked off: {item['name']}. {stats['found']} of {stats['total']}.", "emerald", item_id=item["id"])
        await self._context(f"Tracker auto-checked '{item['name']}'. Progress {stats['found']} of {stats['total']}.")

    async def _on_mission_title(self, text: str, obs: Observation) -> None:
        brief = self._match_mission(text)
        if not brief:
            return
        name = brief["mission_name"]
        made = self.director.submit("mission", ADVISORY, persona.mission_prep(brief), f"mission-{name}", zone=obs.zone, ttl=90, repeat_after=900)
        if made:
            self._log_event("mission", f"Job starting: {name.replace(' (template)', '')}.", "info")
            await self._context(f"A mission title is on screen: {name}.")

    def _match_mission(self, text: str) -> dict[str, Any] | None:
        target = re.sub(r"[^a-z0-9 ]+", " ", text.lower()).strip()
        if len(target) < 5:
            return None
        best, best_score = None, 0.84
        for mission in self.kb.missions():
            name = re.sub(r"[^a-z0-9 ]+", " ", mission["mission_name"].lower().replace("(template)", "")).strip()
            if len(name) < 5:
                continue
            score = 1.0 if name in target else difflib.SequenceMatcher(None, name, target).ratio()
            if score > best_score:
                best, best_score = mission, score
        return best

    # ---------------------------------------------------------------- comms
    async def _deliver(self, callout: Callout) -> None:
        self.kb.log_alert(callout.kind, callout.priority, callout.text, callout.zone, callout.item_id, "spoken" if callout.spoken else "shown")
        self._log_event(callout.kind, callout.text, TONE[callout.priority], item_id=callout.item_id, spoken=callout.spoken, callout_id=callout.id)
        await self.hub.broadcast("alert", callout.to_dict())
        if not callout.spoken:
            return
        if self.agent.live:
            await self.agent.inject(f"[EVENT {callout.priority}] {callout.text}", speak=True)
        else:
            await self._say(callout.text, kind=callout.priority, pin=False)

    async def _context(self, fact: str) -> None:
        """Silent background fact for the voice model. Never spoken."""
        if self.agent.live:
            await self.agent.inject(f"[STATE] {fact}", speak=False)

    async def _say(self, text: str, kind: str = "reply", pin: bool = True) -> None:
        """A complete handler line produced locally (cloud voice offline)."""
        entry = self._transcript_entry("handler", text, final=True, source="local")
        await self.hub.broadcast("transcript", entry)
        await self.hub.broadcast("speak", {"text": text, "kind": kind})
        if pin:
            self._reply = {"id": entry["id"], "text": text, "kind": "reply", "priority": "reply", "wall_time": time.time(), "mono": time.monotonic()}

    def _transcript_entry(self, role: str, text: str, final: bool, source: str) -> dict[str, Any]:
        entry = {"id": next(self._ids), "role": role, "text": text, "final": final, "source": source, "at": time.time()}
        self.transcript.append(entry)
        return entry

    async def handle_text(self, text: str) -> dict[str, Any]:
        """A typed command from the HUD."""
        text = text.strip()[:500]
        if not text:
            return {"ok": False, "error": "Empty command."}
        await self.hub.broadcast("transcript", self._transcript_entry("player", text, final=True, source="typed"))
        if self.agent.live and await self.agent.send_text(text):
            return {"ok": True, "mode": "cloud"}
        reply = await self.local.handle(text)
        await self._say(reply)
        return {"ok": True, "mode": "local", "reply": reply}

    async def _agent_event(self, kind: str, data: dict[str, Any]) -> None:
        if kind == "transcript":
            key = (data["role"], data["turn"])
            entry = self._cloud_entries.get(key)
            if entry is None:
                entry = self._transcript_entry(data["role"], data["text"], final=False, source="cloud")
                self._cloud_entries[key] = entry
            entry["text"], entry["final"] = data["text"], bool(data.get("final"))
            if entry["final"]:
                self._cloud_entries.pop(key, None)
                if data["role"] == "handler":
                    self._reply = {"id": entry["id"], "text": entry["text"], "kind": "reply", "priority": "reply", "wall_time": time.time(), "mono": time.monotonic()}
            await self.hub.broadcast("transcript", entry)
        elif kind == "interrupted":
            self.local_audio.flush()
            await self.hub.send_audio_control({"type": "flush"})
        elif kind == "agent":
            self._dirty = True
            await self.hub.broadcast("agent", self.agent_status())

    async def _agent_audio(self, pcm: bytes) -> None:
        self.local_audio.play(pcm)
        await self.hub.send_audio(pcm)

    def agent_status(self) -> dict[str, Any]:
        return {**self.agent.status(), "local_audio": self.local_audio.status()}

    def _log_event(self, kind: str, text: str, tone: str = "info", **extra: Any) -> dict[str, Any]:
        entry = {"id": next(self._ids), "at": time.time(), "kind": kind, "text": text, "tone": tone, **extra}
        self.events.appendleft(entry)
        self.hub.publish("event", entry)  # safe from worker threads too
        return entry

    # -------------------------------------------------------- tool services
    def position(self) -> dict[str, Any]:
        o = self.obs
        return {"zone": o.zone, "region": o.region, "x": o.x, "y": o.y, "heading": o.heading, "source": o.position_source}

    async def save_clip(self, label: str = "", reason: str = "manual", duration: int | None = None) -> dict[str, Any]:
        duration = int(duration or self.settings.clip_seconds)
        try:
            info = await asyncio.to_thread(self.ring.save_clip, label or reason, duration)
        except ClipError as exc:
            return {"ok": False, "error": str(exc)}
        said = [e["text"] for e in list(self.transcript)[-6:] if e.get("final") and e.get("text")]
        clip = self.kb.add_clip(
            filename=info["filename"], thumb=info["thumb"], duration=info["duration"], reason=reason, label=label,
            region=self.obs.region, zone=self.obs.zone, transcript=" / ".join(said)[-400:],
        )
        self._dirty = True
        await self.hub.broadcast("clip", clip)
        self._log_event("clip", f"Clipped {round(info['duration'])}s: {label or reason}.", "emerald", clip_id=clip["id"])
        return {"ok": True, "clip": {"id": clip["id"], "filename": clip["filename"], "duration": clip["duration"], "label": clip["label"]}}

    async def _auto_clip(self, event: str) -> None:
        await asyncio.sleep(AUTO_CLIP_DELAY)
        result = await self.save_clip(event.replace("_", " "), reason=f"auto:{event}")
        if not result.get("ok"):
            return
        autos = [c for c in self.kb.list_clips(limit=500) if str(c["reason"]).startswith("auto:")]
        for old in autos[AUTO_CLIP_KEEP:]:
            await self.delete_clip(old["id"])

    async def delete_clip(self, clip_id: int) -> bool:
        clip = self.kb.delete_clip(clip_id)
        if not clip:
            return False
        for name in (clip["filename"], clip.get("thumb")):
            if name:
                with contextlib.suppress(OSError):
                    (self.settings.clips_dir / name).unlink()
        await self.hub.broadcast("clip_deleted", {"id": clip_id})
        return True

    async def set_lighting(self, scene: str) -> dict[str, Any]:
        status = await self.lights.set_manual(None if scene == "auto" else scene)
        self._dirty = True
        return {"ok": True, "scene": scene, "delivered_to": [a.get("adapter", "lights") for a in status["adapters"]] or ["log only, no bridge paired"]}

    async def broadcast(self, kind: str, data: Any) -> None:
        self._dirty = True
        await self.hub.broadcast(kind, data)

    def hold_tips(self, minutes: float) -> int:
        minutes = max(1.0, min(120.0, float(minutes)))
        self.director.snooze(minutes * 60)
        return round(minutes)

    def last_offer_item(self) -> str | None:
        return self.director.last_offer_item

    def item_resolved(self, item_id: str) -> None:
        self.director.resolve_item(item_id)
        self._dirty = True

    def sitrep(self) -> dict[str, Any]:
        profile = self.kb.get_profile()
        o = self.obs
        return {
            "zone": o.zone, "region": o.region, "street": o.street,
            "position_confidence": {"gps": "minimap fix", "zone": "zone name only", "none": "unknown"}[o.position_source],
            "wanted_level": o.wanted_level, "paused": o.paused,
            "identified": [k for k, v in profile["id_flags"].items() if v],
            "unbanked_cash": profile["unbanked_cash"], "cash_over_threshold": profile["cash_over_threshold"],
            "active_vehicle": profile["active_vehicle"],
            "nearby_unchecked": len(self.nearby()),
            "held_tips": len(self.director.snapshot()["held"]),
        }

    # --------------------------------------------------------------- toggles
    async def set_toggles(self, values: dict[str, Any]) -> dict[str, bool]:
        for key in self.toggles:
            if key in values:
                self.toggles[key] = bool(values[key])
        self.agent.mic_muted = self.toggles["mic_muted"]
        self.director.proactive = self.toggles["proactive"]
        await self.lights.set_enabled(self.toggles["lights_sync"])
        await self.lights.set_frozen(self.toggles["lights_frozen"])
        if "snooze" in values:
            self.director.snooze() if values["snooze"] else self.director.unsnooze()
        self._dirty = True
        return self.toggles

    # ----------------------------------------------------------------- state
    def nearby(self, limit: int = 8) -> list[dict[str, Any]]:
        o = self.obs
        if not o.zone and o.x is None:
            return []
        gps = o.position_source == "gps"
        items = self.kb.nearby(zone=o.zone or None, x=o.x if gps else None, y=o.y if gps else None, radius=600, limit=limit)
        if gps and len(items) < limit and o.zone:
            seen = {i["id"] for i in items}
            items += [i for i in self.kb.nearby(zone=o.zone, limit=limit) if i["id"] not in seen][: limit - len(items)]
        for item in items:
            if gps and item.get("x") is not None:
                call = relative_callout(o.x, o.y, o.heading, item["x"], item["y"], self.settings.world_units_per_block)
                item["where"], item["distance"] = call["phrase"], call["distance"]
        return items

    def _slow_state(self) -> dict[str, Any]:
        now = time.monotonic()
        if self._dirty or now - self._slow_at >= 1.0:
            stats = self.kb.stats()
            self._slow = {
                "profile": self.kb.get_profile(),
                "trunk": self.kb.get_trunk(),
                "nearby": self.nearby(),
                "stats": {"found": stats["found"], "total": stats["total"], "percent": stats["percent"], "sample_items": stats["counts"].get("sample_items", 0)},
                "lights": self.lights.status(),
                "clipper": self.ring.status(),
                "agent": self.agent_status(),
                "feed": self.feed_status(),
            }
            self._slow_at, self._dirty = now, False
        return self._slow

    def state(self) -> dict[str, Any]:
        comms = self.director.snapshot()
        now_line = comms["now"]
        if self._reply and (now_line is None or self._reply["wall_time"] >= now_line["wall_time"]):
            now_line = {k: v for k, v in self._reply.items() if k != "mono"}
        scene = self.ingest.current_scene() if self.synthetic else None
        return {
            "version": __version__,
            "obs": self.obs.to_dict(),
            "comms": {**comms, "now": now_line},
            "toggles": self.toggles,
            "engines": {"ocr": self.obs.ocr, "gps": self.obs.gps, "map": self.map_kind},
            "mock": {"synthetic": self.synthetic, "manual": bool(self.synthetic and self.ingest.director.manual), "scene": scene.to_dict() if scene else None},
            **self._slow_state(),
        }

    def snapshot(self) -> dict[str, Any]:
        """Everything a HUD needs when it first connects."""
        return {"state": self.state(), "transcript": list(self.transcript), "events": list(self.events)[:30]}

    async def _broadcast_state(self) -> None:
        if not self.hub.clients:
            return
        state = self.state()
        # Position jitters every frame: round it before deciding whether anything changed.
        probe = repr({**state, "obs": {**state["obs"], "x": round(state["obs"]["x"] or 0, -1), "y": round(state["obs"]["y"] or 0, -1), "heading": round((state["obs"]["heading"] or 0) / 10), "gps_confidence": 0}, "clipper": None, "agent": {**state["agent"], "frames_sent": 0}})
        now = time.monotonic()
        if probe != self._last_state_json or now - self._last_state_at >= 2.0:
            self._last_state_json, self._last_state_at = probe, now
            await self.hub.broadcast("state", state)

