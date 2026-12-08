"""Every agent tool, run through the router with stand-in services (no network, no hardware)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from backend.agent import DECLARATIONS, LocalHandler, ToolRouter

REQUIRED_TOOLS = {
    "get_mission_briefing", "get_nearby_collectibles", "mark_collectible_found", "get_criminal_profile",
    "update_criminal_profile", "get_trunk_inventory", "update_trunk_inventory", "search_leonida_kb",
    "trigger_instant_clip", "set_room_lighting",
}


class FakeServices:
    def __init__(self) -> None:
        self.pos: dict[str, Any] = {"zone": "Ocean Beach", "region": "Vice City", "x": None, "y": None, "heading": None}
        self.events: list[tuple[str, Any]] = []
        self.clips: list[tuple[str, str]] = []
        self.scenes: list[str] = []
        self.held: list[float] = []
        self.resolved: list[str] = []
        self.last_offer: str | None = None

    def position(self) -> dict[str, Any]:
        return self.pos

    async def save_clip(self, label: str, reason: str) -> dict[str, Any]:
        self.clips.append((label, reason))
        return {"ok": True, "clip": {"id": 1, "label": label, "reason": reason}}

    async def set_lighting(self, scene: str) -> dict[str, Any]:
        self.scenes.append(scene)
        return {"ok": True, "scene": scene}

    async def broadcast(self, kind: str, data: Any) -> None:
        self.events.append((kind, data))

    def hold_tips(self, minutes: float) -> float:
        self.held.append(minutes)
        return minutes

    def last_offer_item(self) -> str | None:
        return self.last_offer

    def item_resolved(self, item_id: str) -> None:
        self.resolved.append(item_id)

    def sitrep(self) -> dict[str, Any]:
        return {"zone": self.pos["zone"], "region": self.pos["region"], "wanted_level": 0, "paused": False,
                "identified": [], "unbanked_cash": 0, "cash_over_threshold": False, "unchecked_here": 3, "held": 0}


@pytest.fixture
def services() -> FakeServices:
    return FakeServices()


@pytest.fixture
def tools(kb, services) -> ToolRouter:
    return ToolRouter(kb, services)


def run(coro):
    return asyncio.run(coro)


def test_declarations_cover_every_required_tool(tools):
    declared = {d["name"] for d in DECLARATIONS}
    assert REQUIRED_TOOLS <= declared
    assert declared == set(tools.names), "every declared tool needs a handler and the other way round"
    for d in DECLARATIONS:
        assert d["description"] and d["parameters"]["type"] == "object"


def test_get_mission_briefing(tools, kb):
    name = kb.missions()[0]["mission_name"]
    result = run(tools.call("get_mission_briefing", {"mission_name": name}))
    assert result["ok"] and result["briefing"]["mission_name"] == name
    assert "recommended_weapons" in result["briefing"] and "missable_warnings" in result["briefing"]
    missing = run(tools.call("get_mission_briefing", {"mission_name": "zzzz qqqq"}))
    assert not missing["ok"] and missing["known_missions"]


def test_get_nearby_collectibles_by_coordinates(tools, kb):
    anchor = next(i for i in kb.list_items()["items"] if i["x"] is not None)
    result = run(tools.call("get_nearby_collectibles", {"zone": anchor["zone"], "x": anchor["x"], "y": anchor["y"], "radius": 350}))
    assert result["ok"] and result["position_known"] and result["items"][0]["id"] == anchor["id"]
    assert "starter samples" in result["note"]


def test_get_nearby_collectibles_uses_live_position_and_gives_directions(tools, kb, services):
    anchor = next(i for i in kb.list_items()["items"] if i["x"] is not None)
    services.pos = {"zone": anchor["zone"], "region": anchor["region"], "x": anchor["x"], "y": anchor["y"] + 200, "heading": 0.0}
    result = run(tools.call("get_nearby_collectibles", {}))
    first = next(i for i in result["items"] if i["id"] == anchor["id"])
    assert "ahead" in first["where"]


def test_mark_collectible_found_by_id_name_and_last(tools, kb, services):
    tracked = kb.stats()["tracked"]
    items = [i for i in kb.list_items()["items"] if i["category"] in tracked][:3]
    by_id = run(tools.call("mark_collectible_found", {"item_id": items[0]["id"]}))
    assert by_id["ok"] and by_id["progress"]["found"] == 1
    assert services.resolved == [items[0]["id"]]
    assert any(kind == "item" for kind, _ in services.events)

    by_name = run(tools.call("mark_collectible_found", {"item_id": items[1]["name"]}))
    assert by_name["ok"] and by_name["item"]["id"] == items[1]["id"]

    assert not run(tools.call("mark_collectible_found", {"item_id": "last"}))["ok"]
    services.last_offer = items[2]["id"]
    assert run(tools.call("mark_collectible_found", {"item_id": "last"}))["item"]["id"] == items[2]["id"]
    assert kb.stats()["found"] == 3
    assert not run(tools.call("mark_collectible_found", {"item_id": "qqqq zzzz"}))["ok"]


def test_criminal_profile_tools(tools):
    updated = run(tools.call("update_criminal_profile", {"vehicle_identified": True, "outfit_identified": True, "unbanked_cash": 7400}))
    assert updated["ok"] and updated["profile"]["id_flags"]["vehicle"]
    profile = run(tools.call("get_criminal_profile"))
    assert profile["identified"] == ["outfit", "vehicle"] and set(profile["not_identified"]) == {"face", "weapon"}
    assert profile["unbanked_cash"] == 7400 and profile["cash_over_threshold"]
    run(tools.call("update_criminal_profile", {"vehicle_identified": False}))
    assert run(tools.call("get_criminal_profile"))["identified"] == ["outfit"]


def test_trunk_inventory_tools(tools):
    saved = run(tools.call("update_trunk_inventory", {"vehicle_name": "Cavalcade", "items": ["rifle", "body armor"]}))
    assert saved["ok"] and saved["stash"]["items"] == ["rifle", "body armor"]
    one = run(tools.call("get_trunk_inventory", {"vehicle_name": "Cavalcade"}))
    assert one["stashes"][0]["items"] == ["rifle", "body armor"]
    assert run(tools.call("get_trunk_inventory", {"vehicle_name": "Unknown car"}))["items"] == []
    assert len(run(tools.call("get_trunk_inventory"))["stashes"]) == 1
    assert not run(tools.call("update_trunk_inventory", {"vehicle_name": " ", "items": []}))["ok"]


def test_search_leonida_kb(tools, kb):
    kb.upsert_doc("Fence prices", "Fences pay more for jewelry than electronics.", "economy")
    kb.rebuild_index()
    hit = run(tools.call("search_leonida_kb", {"query": "jewelry", "category": "economy"}))
    assert hit["ok"] and hit["count"] >= 1 and "jewelry" in str(hit["results"]).lower()
    empty = run(tools.call("search_leonida_kb", {"query": "qqqqzzzz"}))
    assert empty["ok"] and empty["count"] == 0 and empty["note"]


def test_trigger_instant_clip(tools, services):
    assert run(tools.call("trigger_instant_clip", {"label": "bridge jump"}))["ok"]
    assert services.clips == [("bridge jump", "voice")]


def test_set_room_lighting(tools, services):
    assert run(tools.call("set_room_lighting", {"scene": "Night Cruise"}))["ok"]
    assert run(tools.call("set_room_lighting", {"scene": "auto"}))["ok"]
    assert services.scenes == ["night_cruise", "auto"]
    assert not run(tools.call("set_room_lighting", {"scene": "disco"}))["ok"]


def test_hold_tips_and_sitrep(tools, services):
    assert run(tools.call("hold_routine_tips", {"minutes": 5}))["held_minutes"] == 5
    assert services.held == [5]
    assert run(tools.call("get_sitrep"))["zone"] == "Ocean Beach"


def test_router_never_raises(tools, services):
    assert not run(tools.call("no_such_tool"))["ok"]
    bad = run(tools.call("get_mission_briefing", {"wrong_arg": 1}))
    assert not bad["ok"] and "Bad arguments" in bad["error"]

    async def boom(label, reason):
        raise RuntimeError("disk full")

    services.save_clip = boom
    assert run(tools.call("trigger_instant_clip", {"label": "x"})) == {"ok": False, "error": "disk full"}


# ------------------------------------------------------------- offline handler
def test_local_handler_understands_short_commands(tools, kb, services):
    handler = LocalHandler(tools)

    assert "Clipped" in run(handler.handle("clip that"))
    assert services.clips[-1][1] == "voice"

    run(handler.handle("they got my plate and my jacket"))
    flags = kb.get_profile()["id_flags"]
    assert flags["vehicle"] and flags["outfit"] and not flags["face"]

    run(handler.handle("I swapped cars"))
    assert not kb.get_profile()["id_flags"]["vehicle"]

    run(handler.handle("I have 7400 cash on me"))
    assert kb.get_profile()["unbanked_cash"] == 7400
    assert "banked" in run(handler.handle("banked it")).lower()
    assert kb.get_profile()["unbanked_cash"] == 0

    run(handler.handle("stash a rifle and body armor in the Cavalcade"))
    assert kb.get_trunk()[0]["vehicle_name"].lower() == "cavalcade"

    run(handler.handle("not now"))
    assert services.held, "not now should hold routine tips"

    run(handler.handle("lights night cruise"))
    assert services.scenes[-1] == "night_cruise"

    assert "Ocean Beach" in run(handler.handle("sitrep"))
    name = kb.missions()[0]["mission_name"]
    assert name in run(handler.handle(f"brief me on {name}"))
    assert run(handler.handle("")) == "Say again."
