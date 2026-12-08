"""Settings for OVERWATCH.

Three layers, later ones win:
1. Defaults in this file.
2. The `.env` file and real environment variables.
3. `data/settings.json`, written by the Settings drawer and Setup wizard in the HUD.

HUD regions of interest (ROIs) live in `config/rois.json` (your calibration) and
fall back to `config/rois.default.json`. All ROI boxes are normalized 0..1 so
they work at any 16:9 resolution.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent

VideoSource = Literal["capture_card", "chiaki", "replay"]

# Settings the HUD is allowed to change at runtime. Everything else is .env only.
RUNTIME_KEYS = {
    "video_source",
    "capture_device_index",
    "capture_width",
    "capture_height",
    "chiaki_window_title",
    "replay_file",
    "gemini_api_key",
    "gemini_live_model",
    "gemini_voice",
    "proactive_video",
    "local_audio",
    "hue_bridge_ip",
    "hue_app_key",
    "hue_group_id",
    "hue_room_name",
    "ha_url",
    "ha_token",
    "ha_scene_prefix",
    "ha_webhook_id",
    "cash_warning_threshold",
    "auto_clip_events",
    "ocr_engine",
}
SECRET_KEYS = {"gemini_api_key", "hue_app_key", "ha_token"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    # --- server
    host: str = "0.0.0.0"
    port: int = 8000
    data_dir: Path = ROOT / "data"
    config_dir: Path = ROOT / "config"
    frontend_dist: Path = ROOT / "frontend" / "dist"

    # --- pillar 1: video ingest
    video_source: VideoSource = "replay"
    capture_device_index: int = 0
    capture_width: int = 1920
    capture_height: int = 1080
    capture_fps: int = 30
    chiaki_window_title: str = "chiaki"
    chiaki_fps: int = 8
    replay_file: str | None = None  # MP4 path. Empty means synthetic test frames.
    replay_width: int = 1920
    replay_height: int = 1080
    replay_fps: int = 15

    # --- ring buffer and clips
    buffer_dir: Path = Path("/tmp/overwatch_buffer")
    buffer_enabled: bool = True
    buffer_fps: int = 15
    buffer_height: int = 720
    segment_seconds: int = 4
    clip_seconds: int = 60
    auto_clip_events: str = "mission_passed,wasted,busted"

    # --- pillar 3: vision
    vision_fps: float = 3.0
    ocr_engine: Literal["auto", "apple", "tesseract", "easyocr", "none"] = "auto"
    map_path: Path | None = None  # defaults to data/maps/leonida_map.png
    world_units_per_block: float = 100.0

    # --- pillar 2: voice agent
    gemini_api_key: str | None = None
    gemini_live_model: str = "gemini-4-live"
    gemini_live_fallback_model: str = "gemini-3.8-live"
    gemini_voice: str | None = None
    proactive_video: bool = True
    agent_fps: float = 1.0
    agent_frame_width: int = 1024
    local_audio: bool = False  # use the Mac's own mic and speaker

    # --- pillar 4: smart room
    hue_bridge_ip: str | None = None
    hue_app_key: str | None = None
    hue_group_id: str | None = None  # grouped_light id for the gaming room
    hue_room_name: str | None = None
    ha_url: str | None = None
    ha_token: str | None = None
    ha_scene_prefix: str = "scene.overwatch_"
    ha_webhook_id: str | None = None

    # --- player defaults
    cash_warning_threshold: int = Field(default=5000, ge=0)

    # --- optional HTTPS so browser microphones work from other devices
    ssl_certfile: str | None = None
    ssl_keyfile: str | None = None

    @field_validator(
        "replay_file", "map_path", "gemini_api_key", "gemini_voice", "hue_bridge_ip", "hue_app_key", "hue_group_id",
        "hue_room_name", "ha_url", "ha_token", "ha_webhook_id", "ssl_certfile", "ssl_keyfile", mode="before",
    )
    @classmethod
    def _blank_means_unset(cls, value: Any) -> Any:
        """A line such as GEMINI_API_KEY= in .env means "not set", not an empty value."""
        return None if isinstance(value, str) and not value.strip() else value

    # ------------------------------------------------------------------ paths
    @property
    def db_path(self) -> Path:
        return self.data_dir / "leonida.db"

    @property
    def clips_dir(self) -> Path:
        return self.data_dir / "clips"

    @property
    def imports_dir(self) -> Path:
        return self.data_dir / "imports"

    @property
    def maps_dir(self) -> Path:
        return self.data_dir / "maps"

    @property
    def resolved_map_path(self) -> Path:
        return self.map_path or (self.maps_dir / "leonida_map.png")

    @property
    def overrides_path(self) -> Path:
        return self.data_dir / "settings.json"

    @property
    def rois_path(self) -> Path:
        return self.config_dir / "rois.json"

    @property
    def rois_default_path(self) -> Path:
        return self.config_dir / "rois.default.json"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.clips_dir, self.imports_dir, self.maps_dir):
            p.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------ runtime overrides
    def load_overrides(self) -> None:
        """Apply data/settings.json on top of the .env values."""
        path = self.overrides_path
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return
        self.apply(data, persist=False)

    def apply(self, values: dict[str, Any], persist: bool = True) -> dict[str, Any]:
        """Update runtime-safe settings. Returns the keys that actually changed."""
        changed: dict[str, Any] = {}
        for key, value in values.items():
            if key not in RUNTIME_KEYS:
                continue
            if isinstance(value, str) and value.strip() == "":
                value = None
            field = type(self).model_fields[key]
            if value is not None:
                try:
                    value = _coerce(field.annotation, value)
                except (TypeError, ValueError):
                    continue
            if getattr(self, key) != value:
                setattr(self, key, value)
                changed[key] = value
        if persist and changed:
            with _lock:
                stored: dict[str, Any] = {}
                if self.overrides_path.exists():
                    try:
                        stored = json.loads(self.overrides_path.read_text())
                    except (OSError, json.JSONDecodeError):
                        stored = {}
                stored.update(changed)
                self.data_dir.mkdir(parents=True, exist_ok=True)
                self.overrides_path.write_text(json.dumps(stored, indent=2, default=str))
        return changed

    def public(self) -> dict[str, Any]:
        """Settings safe to show in the HUD. Secrets are reduced to set / not set."""
        out: dict[str, Any] = {}
        for key in sorted(RUNTIME_KEYS):
            value = getattr(self, key)
            if key in SECRET_KEYS:
                out[key + "_set"] = bool(value)
            else:
                out[key] = str(value) if isinstance(value, Path) else value
        out["gemini_live_fallback_model"] = self.gemini_live_fallback_model
        out["port"] = self.port
        return out


_lock = threading.Lock()


def _coerce(annotation: Any, value: Any) -> Any:
    text = str(annotation)
    if "bool" in text:
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)
    if "int" in text and "str" not in text:
        return int(value)
    if "float" in text:
        return float(value)
    return value


# ---------------------------------------------------------------------- ROIs
ROI_KEYS = ("minimap", "wanted", "cash", "zone", "banner", "pause")


def load_rois(settings: Settings) -> dict[str, Any]:
    """Return {"rois": {...}, "detectors": {...}} from the user file or defaults."""
    base = json.loads(settings.rois_default_path.read_text())
    if settings.rois_path.exists():
        try:
            user = json.loads(settings.rois_path.read_text())
            base["rois"].update({k: v for k, v in user.get("rois", {}).items() if k in ROI_KEYS})
            for name, cfg in user.get("detectors", {}).items():
                base["detectors"].setdefault(name, {}).update(cfg)
        except (OSError, json.JSONDecodeError):
            pass
    return base


def save_rois(settings: Settings, rois: dict[str, dict[str, float]]) -> dict[str, Any]:
    current = load_rois(settings)
    for key, box in rois.items():
        if key not in ROI_KEYS:
            continue
        x = min(max(float(box["x"]), 0.0), 0.99)
        y = min(max(float(box["y"]), 0.0), 0.99)
        w = min(max(float(box["w"]), 0.01), 1.0 - x)
        h = min(max(float(box["h"]), 0.01), 1.0 - y)
        current["rois"][key] = {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}
    settings.config_dir.mkdir(parents=True, exist_ok=True)
    settings.rois_path.write_text(json.dumps(current, indent=2))
    return current


def reset_rois(settings: Settings) -> dict[str, Any]:
    if settings.rois_path.exists():
        settings.rois_path.unlink()
    return load_rois(settings)


def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    settings.load_overrides()
    return settings
