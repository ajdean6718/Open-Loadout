"""Shared fixtures. Every test runs against a throwaway data folder, never the real one."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from backend.config import ROOT, Settings, load_rois
from backend.kb.seed import open_kb


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    shutil.copy(ROOT / "config" / "rois.default.json", config_dir / "rois.default.json")
    s = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        config_dir=config_dir,
        buffer_dir=tmp_path / "buffer",
        frontend_dist=tmp_path / "dist",
        video_source="replay",
        replay_file=None,
        replay_width=960,
        replay_height=540,
        gemini_api_key=None,
        hue_bridge_ip=None,
        hue_app_key=None,
        hue_group_id=None,
        ha_url=None,
        ha_token=None,
        ha_webhook_id=None,
        local_audio=False,
        ocr_engine="auto",
        segment_seconds=1,
    )
    s.ensure_dirs()
    return s


@pytest.fixture
def rois(settings: Settings) -> dict:
    return load_rois(settings)


@pytest.fixture
def kb(tmp_path: Path):
    base = open_kb(tmp_path / "leonida.db")
    yield base
    base.close()


class ScriptedOcr:
    """Stands in for a text reader: each HUD box returns whatever the test scripted for it.

    Boxes are told apart by their pixel size, which is unique per box in the default layout.
    """

    name = "scripted"

    def __init__(self, rois: dict, width: int = 960, height: int = 540) -> None:
        import numpy as np

        from backend.vision import hud

        blank = np.zeros((height, width, 3), np.uint8)
        self._keys = {hud.crop(blank, box).shape[:2]: key for key, box in rois["rois"].items()}
        self.lines: dict[str, list[str]] = {}
        self.reads: list[str] = []

    def read(self, image) -> list[str]:  # noqa: ANN001
        key = self._keys.get(image.shape[:2], "?")
        self.reads.append(key)
        return list(self.lines.get(key, []))


@pytest.fixture
def scripted_ocr(rois: dict) -> ScriptedOcr:
    return ScriptedOcr(rois)
