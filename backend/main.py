"""OVERWATCH server: one local web server for the HUD, the voice link and the setup wizard.

Run with:  python -m backend.main      (or ./start.sh)
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__
from .agent import verify_key
from .agent import audio_local
from .config import ROI_KEYS, Settings, get_settings
from .ingest import list_capture_devices
from .ingest.chiaki import find_window
from .kb import CATEGORIES
from .kb.importer import ImportReport, import_text
from .runtime import Overwatch
from .smarthome import MANUAL_SCENES, SCENES, discover_bridges, pair_bridge

log = logging.getLogger("overwatch.server")

VIDEO_KEYS = {"video_source", "capture_device_index", "capture_width", "capture_height", "chiaki_window_title", "replay_file", "ocr_engine"}
AGENT_KEYS = {"gemini_api_key", "gemini_live_model", "gemini_voice", "proactive_video"}
LIGHT_KEYS = {"hue_bridge_ip", "hue_app_key", "hue_group_id", "hue_room_name", "ha_url", "ha_token", "ha_scene_prefix", "ha_webhook_id"}

NO_BUILD_PAGE = """<!doctype html><meta charset="utf-8"><title>OVERWATCH</title>
<body style="background:#0a0b0c;color:#e6e8ea;font:15px/1.6 ui-monospace,Menlo,monospace;padding:48px;max-width:640px">
<h1 style="font-size:18px;letter-spacing:.08em">OVERWATCH IS RUNNING, THE SCREEN IS NOT BUILT YET</h1>
<p>The server is up, but the HUD files are missing. Stop the server and run <b>./start.sh</b>, which builds the HUD for you.</p>
<p>The API is live at <a style="color:#8fb8de" href="/api/health">/api/health</a>.</p></body>"""


class TextCommand(BaseModel):
    text: str


class FoundBody(BaseModel):
    found: bool = True


class ProfileBody(BaseModel):
    unbanked_cash: int | None = None
    cash_warning_threshold: int | None = None
    id_flags: dict[str, bool] | None = None
    active_vehicle: str | None = None


class TrunkBody(BaseModel):
    vehicle_name: str
    items: list[str] = []


class ClipBody(BaseModel):
    label: str = ""
    duration_sec: int | None = None


class RenameBody(BaseModel):
    label: str


class SceneBody(BaseModel):
    scene: str


class PairBody(BaseModel):
    ip: str


class RoomBody(BaseModel):
    group_id: str
    name: str = ""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.ensure_dirs()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ow = Overwatch(settings)
        app.state.ow = ow
        await ow.start()
        log.info("OVERWATCH %s ready on port %s (video: %s)", __version__, settings.port, ow.feed_status().get("source"))
        try:
            yield
        finally:
            await ow.stop()

    app = FastAPI(title="OVERWATCH", version=__version__, lifespan=lifespan)

    def ow(request: Request) -> Overwatch:
        return request.app.state.ow

    # ------------------------------------------------------------- status
    @app.get("/api/health")
    async def health(request: Request) -> dict[str, Any]:
        o = ow(request)
        return {
            "ok": True,
            "version": __version__,
            "feed": o.feed_status(),
            "agent": o.agent.state,
            "ocr": o.obs.ocr,
            "gps": o.obs.gps,
            "clipper": o.ring.status()["running"],
            "lights": o.lights.status()["configured"],
            "frontend_built": (settings.frontend_dist / "index.html").exists(),
        }

    @app.get("/api/state")
    async def state(request: Request) -> dict[str, Any]:
        return ow(request).snapshot()

    @app.post("/api/toggles")
    async def toggles(request: Request, body: dict[str, Any]) -> dict[str, Any]:
        return {"toggles": await ow(request).set_toggles(body)}

    @app.get("/api/alerts")
    async def alerts(request: Request, limit: int = 50) -> dict[str, Any]:
        return {"alerts": ow(request).kb.recent_alerts(min(limit, 200))}

    @app.delete("/api/comms/{callout_id}")
    async def dismiss(request: Request, callout_id: int) -> dict[str, Any]:
        return {"ok": ow(request).director.dismiss(callout_id)}

    # ------------------------------------------------------------ profile
    @app.get("/api/profile")
    async def get_profile(request: Request) -> dict[str, Any]:
        o = ow(request)
        return {"profile": o.kb.get_profile(), "trunk": o.kb.get_trunk()}

    @app.put("/api/profile")
    async def put_profile(request: Request, body: ProfileBody) -> dict[str, Any]:
        o = ow(request)
        profile = o.kb.update_profile(**body.model_dump())
        await o.broadcast("profile", profile)
        return {"profile": profile}

    @app.put("/api/trunk")
    async def put_trunk(request: Request, body: TrunkBody) -> dict[str, Any]:
        o = ow(request)
        if not body.vehicle_name.strip():
            raise HTTPException(400, "Vehicle name is required.")
        o.kb.update_trunk(body.vehicle_name, body.items)
        await o.broadcast("trunk", o.kb.get_trunk())
        return {"trunk": o.kb.get_trunk()}

    @app.delete("/api/trunk/{vehicle_name}")
    async def delete_trunk(request: Request, vehicle_name: str) -> dict[str, Any]:
        o = ow(request)
        ok = o.kb.delete_trunk(vehicle_name)
        await o.broadcast("trunk", o.kb.get_trunk())
        return {"ok": ok, "trunk": o.kb.get_trunk()}

    # ------------------------------------------------------ knowledge base
    @app.get("/api/kb/meta")
    async def kb_meta(request: Request) -> dict[str, Any]:
        kb = ow(request).kb
        return {"regions": kb.regions(), "zones": kb.zones(), "categories": CATEGORIES, "stats": kb.stats()}

    @app.get("/api/kb/items")
    async def kb_items(
        request: Request, region: str | None = None, category: str | None = None, zone: str | None = None,
        found: bool | None = None, q: str | None = None, limit: int = 200, offset: int = 0,
    ) -> dict[str, Any]:
        return ow(request).kb.list_items(
            region=region or None, category=category or None, zone=zone or None, found=found, q=q or None,
            limit=max(1, min(limit, 1000)), offset=max(0, offset),
        )

    @app.post("/api/kb/items/{item_id}/found")
    async def kb_found(request: Request, item_id: str, body: FoundBody) -> dict[str, Any]:
        o = ow(request)
        item = o.kb.set_found(item_id, body.found)
        if item is None:
            raise HTTPException(404, "No such item.")
        if body.found:
            o.item_resolved(item_id)
        stats = o.kb.stats()
        await o.broadcast("item", {"item": item, "stats": stats})
        return {"item": item, "stats": stats}

    @app.get("/api/kb/nearby")
    async def kb_nearby(request: Request) -> dict[str, Any]:
        o = ow(request)
        return {"position": o.position(), "items": o.nearby(limit=20)}

    @app.get("/api/kb/search")
    async def kb_search(request: Request, q: str, category: str | None = None, limit: int = 20) -> dict[str, Any]:
        kb = ow(request).kb
        hits = kb.search(q, category=category or None, limit=max(1, min(limit, 50)))
        return {"query": q, "results": [kb.resolve_hit(h) for h in hits]}

    @app.get("/api/kb/missions")
    async def kb_missions(request: Request) -> dict[str, Any]:
        return {"missions": ow(request).kb.missions()}

    @app.post("/api/kb/import")
    async def kb_import(request: Request, files: list[UploadFile] = File(...), source: str = Form("")) -> dict[str, Any]:
        o = ow(request)
        total = ImportReport(source=source.strip() or "upload")
        results = []
        for upload in files:
            name = Path(upload.filename or "upload").name
            raw = await upload.read()
            if len(raw) > 60_000_000:
                results.append({"file": name, "error": "File is larger than 60 MB."})
                continue
            safe = re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:120] or "upload"
            (settings.imports_dir / safe).write_bytes(raw)
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("latin-1")
            try:
                report = await asyncio.to_thread(import_text, o.kb, text, name, source.strip() or None)
            except Exception as exc:  # noqa: BLE001 - report the bad file, keep going
                results.append({"file": name, "error": str(exc)})
                continue
            total.merge(report)
            results.append({"file": name, **report.as_dict()})
        if o.watcher:
            o.watcher.resolver.reload(o.kb.zone_names())
        await o.broadcast("kb", {"stats": o.kb.stats()})
        return {"files": results, "total": total.as_dict(), "stats": o.kb.stats()}

    # --------------------------------------------------------------- clips
    @app.get("/api/clips")
    async def clips(request: Request) -> dict[str, Any]:
        o = ow(request)
        return {"clips": o.kb.list_clips(), "buffer": o.ring.status()}

    @app.post("/api/clips")
    async def clip_now(request: Request, body: ClipBody) -> dict[str, Any]:
        result = await ow(request).save_clip(body.label.strip()[:60], "manual", body.duration_sec)
        if not result.get("ok"):
            return JSONResponse(result, status_code=409)
        return result

    @app.patch("/api/clips/{clip_id}")
    async def clip_rename(request: Request, clip_id: int, body: RenameBody) -> dict[str, Any]:
        clip = ow(request).kb.rename_clip(clip_id, body.label.strip()[:80])
        if clip is None:
            raise HTTPException(404, "No such clip.")
        await ow(request).broadcast("clip", clip)
        return {"clip": clip}

    @app.delete("/api/clips/{clip_id}")
    async def clip_delete(request: Request, clip_id: int) -> dict[str, Any]:
        if not await ow(request).delete_clip(clip_id):
            raise HTTPException(404, "No such clip.")
        return {"ok": True}

    # ---------------------------------------------------------------- feed
    @app.get("/api/feed/frame.jpg")
    async def feed_frame(request: Request, w: int = 960) -> Response:
        jpeg = await asyncio.to_thread(ow(request).frame_jpeg, max(160, min(w, 1920)))
        if jpeg is None:
            raise HTTPException(503, "No picture yet.")
        return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/feed/mjpeg")
    async def feed_mjpeg(request: Request, w: int = 960, fps: float = 6.0) -> StreamingResponse:
        o = ow(request)
        delay = 1.0 / max(1.0, min(fps, 12.0))

        async def stream():
            while not await request.is_disconnected():
                jpeg = await asyncio.to_thread(o.frame_jpeg, max(160, min(w, 1280)))
                if jpeg:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n"
                await asyncio.sleep(delay)

        return StreamingResponse(stream(), media_type="multipart/x-mixed-replace; boundary=frame", headers={"Cache-Control": "no-store"})

    @app.get("/api/feed/sources")
    async def feed_sources(request: Request) -> dict[str, Any]:
        o = ow(request)
        devices = await asyncio.to_thread(list_capture_devices)
        window = await asyncio.to_thread(find_window, settings.chiaki_window_title)
        return {
            "current": o.feed_status(),
            "capture_devices": devices,
            "chiaki_window": window,
            "replay_file": settings.replay_file,
            "options": ["capture_card", "chiaki", "replay"],
        }

    @app.post("/api/feed/source")
    async def feed_source(request: Request, body: dict[str, Any]) -> dict[str, Any]:
        if body.get("video_source") not in (None, "capture_card", "chiaki", "replay"):
            raise HTTPException(400, "Unknown video source.")
        return {"feed": await ow(request).set_source(body)}

    @app.post("/api/feed/probe")
    async def feed_probe(request: Request, body: dict[str, Any]) -> dict[str, Any]:
        source = body.get("video_source")
        if source not in ("capture_card", "chiaki", "replay"):
            raise HTTPException(400, "Unknown video source.")
        return await asyncio.to_thread(ow(request).probe_source, source)

    @app.post("/api/feed/replay-upload")
    async def replay_upload(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(file.filename or "replay.mp4").name)[:120]
        if not name.lower().endswith((".mp4", ".mov", ".mkv", ".m4v")):
            raise HTTPException(400, "Upload an MP4, MOV or MKV recording.")
        folder = settings.data_dir / "replay"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        with target.open("wb") as out:
            await asyncio.to_thread(shutil.copyfileobj, file.file, out)
        return {"feed": await ow(request).set_source({"video_source": "replay", "replay_file": str(target)}), "file": name}

    @app.post("/api/map")
    async def map_upload(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        raw = await file.read()
        if len(raw) > 80_000_000:
            raise HTTPException(400, "Map image is larger than 80 MB.")
        if cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE) is None:
            raise HTTPException(400, "That file could not be read as an image. Use a PNG or JPG of the full map.")
        settings.maps_dir.mkdir(parents=True, exist_ok=True)
        settings.resolved_map_path.write_bytes(raw)
        o = ow(request)
        await o._load_map()
        return {"ok": o.map_kind == "user", "map": o.map_kind, "error": None if o.map_kind == "user" else "That file could not be read as a map image."}

    @app.post("/api/dev/scene")
    async def dev_scene(request: Request, body: dict[str, Any]) -> dict[str, Any]:
        return ow(request).set_mock_scene(None if body.get("auto") else body)

    # ---------------------------------------------------------------- ROIs
    @app.get("/api/rois")
    async def get_rois(request: Request) -> dict[str, Any]:
        return {**ow(request).rois, "keys": list(ROI_KEYS), "customized": settings.rois_path.exists()}

    @app.put("/api/rois")
    async def put_rois(request: Request, body: dict[str, Any]) -> dict[str, Any]:
        rois = body.get("rois", body)
        try:
            saved = ow(request).set_rois({k: v for k, v in rois.items() if k in ROI_KEYS})
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(400, f"Bad region: {exc}") from exc
        return {**saved, "customized": True}

    @app.delete("/api/rois")
    async def delete_rois(request: Request) -> dict[str, Any]:
        return {**ow(request).set_rois(None), "customized": False}

    # -------------------------------------------------------------- lights
    @app.get("/api/lights")
    async def lights(request: Request) -> dict[str, Any]:
        return {**ow(request).lights.status(), "scenes": [{"name": n, "label": SCENES[n].label} for n in MANUAL_SCENES]}

    @app.post("/api/lights/scene")
    async def lights_scene(request: Request, body: SceneBody) -> dict[str, Any]:
        if body.scene not in (*MANUAL_SCENES, "auto"):
            raise HTTPException(400, "Unknown scene.")
        return await ow(request).set_lighting(body.scene)

    @app.get("/api/hue/discover")
    async def hue_discover() -> dict[str, Any]:
        try:
            return {"bridges": await discover_bridges()}
        except Exception as exc:  # noqa: BLE001 - no internet or no bridge is a normal answer
            return {"bridges": [], "error": str(exc)}

    @app.post("/api/hue/pair")
    async def hue_pair(request: Request, body: PairBody) -> dict[str, Any]:
        result = await pair_bridge(body.ip.strip())
        if result.get("ok"):
            settings.apply({"hue_bridge_ip": body.ip.strip(), "hue_app_key": result["app_key"]})
            ow(request).lights.configure()
            result = {"ok": True, "paired": True}  # the key stays on the server
        return result

    @app.get("/api/hue/rooms")
    async def hue_rooms(request: Request) -> dict[str, Any]:
        hue = ow(request).lights.hue
        if hue is None:
            return {"rooms": [], "error": "Pair the Hue bridge first."}
        try:
            return {"rooms": await hue.rooms(), "selected": settings.hue_group_id}
        except Exception as exc:  # noqa: BLE001
            return {"rooms": [], "error": str(exc)}

    @app.post("/api/hue/select")
    async def hue_select(request: Request, body: RoomBody) -> dict[str, Any]:
        settings.apply({"hue_group_id": body.group_id, "hue_room_name": body.name})
        ow(request).lights.configure()
        return {"ok": True, "lights": ow(request).lights.status()}

    # --------------------------------------------------------------- agent
    @app.get("/api/agent/status")
    async def agent_status(request: Request) -> dict[str, Any]:
        return ow(request).agent_status()

    @app.post("/api/agent/verify")
    async def agent_verify(request: Request) -> dict[str, Any]:
        return await verify_key(settings, ow(request).tools)

    @app.post("/api/agent/restart")
    async def agent_restart(request: Request) -> dict[str, Any]:
        await ow(request).agent.restart()
        return ow(request).agent_status()

    @app.post("/api/agent/text")
    async def agent_text(request: Request, body: TextCommand) -> dict[str, Any]:
        return await ow(request).handle_text(body.text)

    @app.get("/api/audio/devices")
    async def audio_devices() -> dict[str, Any]:
        ok, reason = audio_local.available()
        return {"available": ok, "reason": reason, "devices": await asyncio.to_thread(audio_local.list_devices) if ok else []}

    # ------------------------------------------------------------ settings
    @app.get("/api/settings")
    async def get_settings_api() -> dict[str, Any]:
        return settings.public()

    @app.put("/api/settings")
    async def put_settings(request: Request, body: dict[str, Any]) -> dict[str, Any]:
        o = ow(request)
        changed = settings.apply(body)
        keys = set(changed)
        if keys & VIDEO_KEYS:
            await o.set_source({})
        if keys & AGENT_KEYS:
            await o.agent.restart()
        if keys & LIGHT_KEYS:
            o.lights.configure()
        if "local_audio" in keys:
            o.local_audio.start() if settings.local_audio else o.local_audio.stop()
        if "cash_warning_threshold" in keys:
            await o.broadcast("profile", o.kb.update_profile(cash_warning_threshold=settings.cash_warning_threshold))
        return {"changed": sorted(keys), "settings": settings.public()}

    # ---------------------------------------------------------- websockets
    @app.websocket("/ws")
    async def ws_main(ws: WebSocket) -> None:
        o: Overwatch = ws.app.state.ow
        await ws.accept()
        await ws.send_text(json.dumps({"type": "hello", "data": o.snapshot()}, default=str))
        o.hub.clients.add(ws)
        try:
            while True:
                message = json.loads(await ws.receive_text())
                kind = message.get("type")
                if kind == "text":
                    await o.handle_text(str(message.get("text", "")))
                elif kind == "toggles":
                    await o.set_toggles(message.get("data") or {})
                elif kind == "ping":
                    await ws.send_text('{"type":"pong","data":null}')
        except (WebSocketDisconnect, RuntimeError, json.JSONDecodeError):
            pass
        finally:
            o.hub.clients.discard(ws)

    @app.websocket("/ws/audio")
    async def ws_audio(ws: WebSocket) -> None:
        """Up: 16 kHz mono PCM16 from the browser mic. Down: 24 kHz mono PCM16 from the handler."""
        o: Overwatch = ws.app.state.ow
        await ws.accept()
        o.hub.audio_clients.add(ws)
        await ws.send_text(json.dumps({"type": "ready", "input_rate": 16000, "output_rate": 24000, "cloud": o.agent.live}))
        try:
            while True:
                message = await ws.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("bytes"):
                    await o.agent.send_audio(message["bytes"])
                elif message.get("text"):
                    with contextlib.suppress(json.JSONDecodeError):
                        if json.loads(message["text"]).get("type") == "ptt_end":
                            await o.agent.end_audio()
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            o.hub.audio_clients.discard(ws)

    # -------------------------------------------------------------- static
    settings.clips_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/media/clips", StaticFiles(directory=settings.clips_dir), name="clips")
    dist = settings.frontend_dist
    if (dist / "assets").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> Response:
        if path.startswith(("api/", "ws", "media/")):
            raise HTTPException(404, "Not found.")
        index = dist / "index.html"
        if not index.exists():
            return HTMLResponse(NO_BUILD_PAGE)
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s  %(message)s", datefmt="%H:%M:%S")
    settings = get_settings()
    tls = {}
    if settings.ssl_certfile and settings.ssl_keyfile:
        tls = {"ssl_certfile": str(settings.ssl_certfile), "ssl_keyfile": str(settings.ssl_keyfile)}
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning", **tls)


if __name__ == "__main__":
    main()
