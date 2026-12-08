"""The web server in replay mode: REST, WebSockets, the built HUD, and the live loop end to end."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import ROOT, Settings
from backend.main import create_app

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


def make_settings(root: Path, with_frontend: bool = True) -> Settings:
    config_dir = root / "config"
    config_dir.mkdir(parents=True)
    shutil.copy(ROOT / "config" / "rois.default.json", config_dir / "rois.default.json")
    dist = root / "dist"
    if with_frontend:
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("<!doctype html><title>OVERWATCH</title><div id=root></div>")
        (dist / "assets" / "app.js").write_text("console.log('hud')")
    return Settings(
        _env_file=None, data_dir=root / "data", config_dir=config_dir, buffer_dir=root / "buffer", frontend_dist=dist,
        video_source="replay", replay_file=None, replay_width=1280, replay_height=720,
        gemini_api_key=None, hue_bridge_ip=None, hue_app_key=None, hue_group_id=None,
        ha_url=None, ha_token=None, ha_webhook_id=None, local_audio=False,
        segment_seconds=1, clip_seconds=6, buffer_height=360, buffer_fps=10,
    )


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    settings = make_settings(tmp_path_factory.mktemp("overwatch"))
    with TestClient(create_app(settings)) as c:
        c.settings = settings
        yield c


def wait_for(client: TestClient, condition, seconds: float = 12.0):
    deadline = time.monotonic() + seconds
    snapshot = None
    while time.monotonic() < deadline:
        snapshot = client.get("/api/state").json()
        if condition(snapshot):
            return snapshot
        time.sleep(0.25)
    raise AssertionError(f"timed out, last state: {json.dumps(snapshot)[:900]}")


def hold_scene(client: TestClient, **scene):
    assert client.post("/api/dev/scene", json=scene).status_code == 200


# ------------------------------------------------------------------ booting
def test_boots_in_replay_mode_with_everything_optional_missing(client):
    health = client.get("/api/health").json()
    assert health["ok"] and health["frontend_built"]
    assert health["feed"]["source"] == "replay" and health["feed"]["synthetic"]
    assert health["agent"] == "no_key" and health["lights"] is False


def test_state_snapshot_has_what_the_hud_needs(client):
    snap = wait_for(client, lambda s: s["state"]["feed"]["alive"])
    state = snap["state"]
    for key in ("obs", "comms", "toggles", "engines", "profile", "trunk", "nearby", "stats", "lights", "clipper", "agent", "feed", "mock"):
        assert key in state, key
    assert set(state["toggles"]) == {"mic_muted", "proactive", "lights_sync", "lights_frozen"}
    assert state["agent"]["mode"] == "local"
    assert "transcript" in snap and "events" in snap


def test_built_hud_is_served_with_spa_fallback(client):
    home = client.get("/")
    assert home.status_code == 200 and "OVERWATCH" in home.text
    assert client.get("/tracker").text == home.text, "deep links load the app"
    assert client.get("/assets/app.js").text == "console.log('hud')"
    assert client.get("/api/does-not-exist").status_code == 404
    assert "OVERWATCH" in client.get("/..%2F..%2Fetc%2Fpasswd").text, "no file outside the build is ever served"


def test_missing_build_shows_a_plain_help_page(tmp_path):
    with TestClient(create_app(make_settings(tmp_path, with_frontend=False))) as c:
        page = c.get("/")
        assert page.status_code == 200 and "start.sh" in page.text
        assert c.get("/api/health").json()["frontend_built"] is False


def test_live_frame_endpoint_returns_a_jpeg(client):
    wait_for(client, lambda s: s["state"]["feed"]["alive"])
    frame = client.get("/api/feed/frame.jpg?w=480")
    assert frame.status_code == 200 and frame.content[:2] == b"\xff\xd8"
    sources = client.get("/api/feed/sources").json()
    assert sources["options"] == ["capture_card", "chiaki", "replay"]
    assert client.post("/api/feed/source", json={"video_source": "vhs"}).status_code == 400


def test_unavailable_source_falls_back_to_replay(client):
    probe = client.post("/api/feed/probe", json={"video_source": "capture_card"}).json()
    assert probe["ok"] is False and probe["error"]
    feed = client.post("/api/feed/source", json={"video_source": "capture_card"}).json()["feed"]
    assert feed["source"] == "replay" and feed["fallback_reason"], "the app keeps running on test frames"
    client.post("/api/feed/source", json={"video_source": "replay"})
    wait_for(client, lambda s: s["state"]["feed"]["alive"] and not s["state"]["feed"]["fallback_reason"])


# ----------------------------------------------------------- knowledge base
def test_kb_endpoints(client):
    meta = client.get("/api/kb/meta").json()
    assert len(meta["regions"]) == 6 and meta["stats"]["total"] > 0
    page = client.get("/api/kb/items", params={"region": "Vice City", "found": "false", "limit": 5}).json()
    assert page["total"] >= 5 and len(page["items"]) == 5 and all(i["region"] == "Vice City" for i in page["items"])
    assert client.get("/api/kb/missions").json()["missions"]
    hits = client.get("/api/kb/search", params={"q": "wanted"}).json()["results"]
    assert hits and "title" in hits[0]

    item = page["items"][0]
    done = client.post(f"/api/kb/items/{item['id']}/found", json={"found": True}).json()
    assert done["item"]["found"] == 1
    undone = client.post(f"/api/kb/items/{item['id']}/found", json={"found": False}).json()
    assert undone["item"]["found"] == 0
    assert client.post("/api/kb/items/nope/found", json={"found": True}).status_code == 404


def test_drag_and_drop_import(client):
    markers = json.dumps([{"name": "Card - api pier", "category": "collectible card", "zone": "Ocean Beach", "x": 7800, "y": 6900}])
    files = [
        ("files", ("markers.json", markers, "application/json")),
        ("files", ("tips.md", "# Pier tips\nThe api pier card sits under the boardwalk.\n", "text/markdown")),
        ("files", ("photo.exe", b"MZ", "application/octet-stream")),
    ]
    result = client.post("/api/kb/import", files=files, data={"source": "api-test"}).json()
    assert result["total"]["items"] == 1 and result["total"]["docs"] == 1 and result["total"]["skipped"] == 1
    assert client.get("/api/kb/items", params={"q": "api pier"}).json()["total"] >= 1
    assert (client.settings.imports_dir / "markers.json").exists()


def test_profile_and_trunk_endpoints(client):
    profile = client.put("/api/profile", json={"id_flags": {"vehicle": True}, "unbanked_cash": 6100}).json()["profile"]
    assert profile["id_flags"]["vehicle"] and profile["cash_over_threshold"]
    trunk = client.put("/api/trunk", json={"vehicle_name": "Cavalcade", "items": ["rifle"]}).json()["trunk"]
    assert trunk[0]["items"] == ["rifle"]
    both = client.get("/api/profile").json()
    assert both["profile"]["unbanked_cash"] == 6100 and both["trunk"]
    assert client.put("/api/trunk", json={"vehicle_name": " ", "items": []}).status_code == 400
    assert client.delete("/api/trunk/Cavalcade").json()["trunk"] == []
    client.put("/api/profile", json={"id_flags": {"vehicle": False}, "unbanked_cash": 0})


# ------------------------------------------------------- settings and setup
def test_settings_never_echo_secrets(client):
    saved = client.put("/api/settings", json={"ha_token": "super-secret-token", "cash_warning_threshold": 9000, "port": 1})
    body = saved.json()
    assert "super-secret-token" not in saved.text
    assert body["settings"]["ha_token_set"] is True and body["settings"]["cash_warning_threshold"] == 9000
    assert "port" not in body["changed"], "only safe settings can be changed from the browser"
    assert "super-secret-token" not in client.get("/api/settings").text
    assert "super-secret-token" not in client.get("/api/state").text
    stored = json.loads(client.settings.overrides_path.read_text())
    assert stored["ha_token"] == "super-secret-token", "kept on this machine, in the data folder"
    assert client.get("/api/profile").json()["profile"]["cash_warning_threshold"] == 9000
    client.put("/api/settings", json={"ha_token": "", "cash_warning_threshold": 5000})


def test_roi_calibration_round_trip(client):
    rois = client.get("/api/rois").json()
    assert set(rois["keys"]) >= {"minimap", "wanted", "zone", "banner", "cash"} and not rois["customized"]
    moved = dict(rois["rois"]["cash"], x=0.5)
    saved = client.put("/api/rois", json={"rois": {"cash": moved}}).json()
    assert saved["rois"]["cash"]["x"] == 0.5 and saved["customized"]
    assert client.settings.rois_path.exists()
    assert client.put("/api/rois", json={"rois": {"cash": {"x": "left"}}}).status_code == 400
    reset = client.delete("/api/rois").json()
    assert reset["rois"]["cash"]["x"] == rois["rois"]["cash"]["x"] and not reset["customized"]


def test_lights_run_in_log_only_mode_without_a_bridge(client):
    lights = client.get("/api/lights").json()
    assert lights["configured"] is False and [s["name"] for s in lights["scenes"]]
    shown = client.post("/api/lights/scene", json={"scene": "pause_menu"}).json()
    assert shown["ok"] and "log only" in shown["delivered_to"][0]
    assert client.get("/api/lights").json()["log"][0]["scene"] == "pause_menu"
    assert client.post("/api/lights/scene", json={"scene": "disco"}).status_code == 400
    assert client.get("/api/hue/rooms").json() == {"rooms": [], "error": "Pair the Hue bridge first."}
    client.post("/api/lights/scene", json={"scene": "auto"})


def test_map_upload_rejects_a_file_that_is_not_an_image(client):
    bad = client.post("/api/map", files={"file": ("map.png", b"not a picture", "image/png")})
    assert bad.status_code == 400
    assert not client.settings.resolved_map_path.exists()


def test_voice_setup_answers_without_a_key(client):
    assert client.get("/api/agent/status").json()["state"] == "no_key"
    verify = client.post("/api/agent/verify").json()
    assert verify["ok"] is False and "key" in verify["error"].lower()
    assert "available" in client.get("/api/audio/devices").json()


# ---------------------------------------------------- commands and sockets
def test_typed_command_is_answered_locally(client):
    reply = client.post("/api/agent/text", json={"text": "stash a shotgun in the Cavalcade"}).json()
    assert reply["ok"] and reply["mode"] == "local" and "Cavalcade" in reply["reply"]
    snap = client.get("/api/state").json()
    assert snap["state"]["trunk"][0]["items"] == ["shotgun"]
    assert [t["text"] for t in snap["transcript"]][-2:] == ["stash a shotgun in the Cavalcade", reply["reply"]]
    assert client.post("/api/agent/text", json={"text": "  "}).json()["ok"] is False
    client.delete("/api/trunk/Cavalcade")


def test_main_websocket_pushes_hello_then_live_updates(client):
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and "state" in hello["data"]
        ws.send_json({"type": "ping"})
        ws.send_json({"type": "text", "text": "what do they have on me"})
        seen, speak = set(), None
        for _ in range(60):
            message = ws.receive_json()
            seen.add(message["type"])
            if message["type"] == "speak":
                speak = message["data"]
            if {"pong", "transcript", "speak"} <= seen:
                break
        assert {"pong", "transcript", "speak"} <= seen
        assert speak["text"], "offline replies are sent to the browser so it can read them aloud"
        ws.send_json({"type": "toggles", "data": {"proactive": False}})
    snap = wait_for(client, lambda s: s["state"]["toggles"]["proactive"] is False)
    assert snap["state"]["comms"]["proactive"] is False
    client.post("/api/toggles", json={"proactive": True})


def test_audio_websocket_accepts_microphone_frames(client):
    with client.websocket_connect("/ws/audio") as ws:
        ready = ws.receive_json()
        assert ready == {"type": "ready", "input_rate": 16000, "output_rate": 24000, "cloud": False}
        ws.send_bytes(b"\x00\x01" * 1600)
        ws.send_json({"type": "ptt_end"})
    assert client.get("/api/health").json()["ok"], "audio with no cloud session is dropped, not an error"


# ------------------------------------------------------- the live loop itself
def test_wanted_level_triggers_callout_lights_and_freeze(client):
    hold_scene(client, wanted=0, paused=False)
    wait_for(client, lambda s: s["state"]["obs"]["wanted_level"] == 0 and s["state"]["lights"]["scene"] == "night_cruise", 15)
    hold_scene(client, wanted=3)
    snap = wait_for(client, lambda s: s["state"]["obs"]["wanted_level"] == 3 and s["state"]["lights"]["scene"] == "wanted_chase")
    assert snap["state"]["comms"]["now"]["priority"] == "priority"
    assert any(e["kind"] == "wanted" for e in snap["events"])
    assert any(a["kind"] == "wanted" for a in client.get("/api/alerts").json()["alerts"])

    assert client.post("/api/toggles", json={"lights_frozen": True}).json()["toggles"]["lights_frozen"]
    hold_scene(client, wanted=0)
    wait_for(client, lambda s: s["state"]["obs"]["wanted_level"] == 0)
    time.sleep(6)
    assert client.get("/api/state").json()["state"]["lights"]["scene"] == "wanted_chase", "frozen lights do not follow the game"
    client.post("/api/toggles", json={"lights_frozen": False})
    wait_for(client, lambda s: s["state"]["lights"]["scene"] == "night_cruise", 15)


@needs_tesseract
def test_screen_text_drives_zone_cash_and_pause(client):
    hold_scene(client, wanted=0, paused=False, zone="Little Cuba", street="8th Street", cash=7400, banner=None)
    snap = wait_for(client, lambda s: s["state"]["obs"]["zone"] == "Little Cuba" and s["state"]["profile"]["unbanked_cash"] == 7400, 20)
    assert snap["state"]["obs"]["region"] == "Vice City" and snap["state"]["profile"]["cash_over_threshold"]
    assert snap["state"]["nearby"], "the intel panel lists unchecked items for the zone"
    hold_scene(client, paused=True)
    wait_for(client, lambda s: s["state"]["obs"]["paused"] and s["state"]["lights"]["scene"] == "pause_menu", 15)
    hold_scene(client, paused=False)
    wait_for(client, lambda s: not s["state"]["obs"]["paused"])


@needs_ffmpeg
def test_clip_vault_round_trip(client):
    wait_for(client, lambda s: s["state"]["clipper"]["running"] and s["state"]["clipper"]["buffered_seconds"] >= 3, 20)
    made = client.post("/api/clips", json={"label": "bridge jump", "duration_sec": 3})
    assert made.status_code == 200, made.text
    clip = made.json()["clip"]
    listing = client.get("/api/clips").json()
    row = next(c for c in listing["clips"] if c["id"] == clip["id"])
    assert row["label"] == "bridge jump" and row["reason"] == "manual" and row["thumb"]
    video = client.get(f"/media/clips/{row['filename']}")
    assert video.status_code == 200 and video.headers["content-type"] == "video/mp4"
    assert client.get(f"/media/clips/{row['thumb']}").status_code == 200
    assert client.patch(f"/api/clips/{clip['id']}", json={"label": "canal jump"}).json()["clip"]["label"] == "canal jump"
    assert client.delete(f"/api/clips/{clip['id']}").json() == {"ok": True}
    assert not (client.settings.clips_dir / row["filename"]).exists()
    assert client.delete(f"/api/clips/{clip['id']}").status_code == 404


@needs_tesseract
@needs_ffmpeg
def test_mission_passed_banner_is_logged_and_auto_clipped(client):
    hold_scene(client, wanted=0, paused=False, banner=None)
    wait_for(client, lambda s: s["state"]["clipper"]["buffered_seconds"] >= 3, 20)
    before = {c["id"] for c in client.get("/api/clips").json()["clips"]}
    hold_scene(client, banner="MISSION PASSED")
    wait_for(client, lambda s: any("mission passed" in e["text"].lower() for e in s["events"]), 15)
    hold_scene(client, banner=None)
    deadline = time.monotonic() + 20
    new = []
    while time.monotonic() < deadline and not new:
        new = [c for c in client.get("/api/clips").json()["clips"] if c["id"] not in before]
        time.sleep(0.5)
    assert new and new[0]["reason"] == "auto:mission_passed"


def test_resuming_the_demo_loop(client):
    result = client.post("/api/dev/scene", json={"auto": True}).json()
    assert result["manual"] is False
