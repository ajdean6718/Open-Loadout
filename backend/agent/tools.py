"""The tools the handler can call. One router serves both the cloud voice and the local fallback."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Protocol

from ..kb import CATEGORIES, KnowledgeBase, normalize_category
from ..smarthome import MANUAL_SCENES
from ..vision import relative_callout

log = logging.getLogger("overwatch.tools")

FLAG_KEYS = ("face", "outfit", "weapon", "vehicle")


class ToolServices(Protocol):
    """What the tools need from the running app. Tests pass a small fake."""

    def position(self) -> dict[str, Any]: ...                      # zone, region, x, y, heading
    async def save_clip(self, label: str, reason: str) -> dict[str, Any]: ...
    async def set_lighting(self, scene: str) -> dict[str, Any]: ...
    async def broadcast(self, kind: str, data: Any) -> None: ...
    def hold_tips(self, minutes: float) -> int: ...
    def last_offer_item(self) -> str | None: ...
    def item_resolved(self, item_id: str) -> None: ...
    def sitrep(self) -> dict[str, Any]: ...


def _obj(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


_STR, _NUM, _INT, _BOOL = {"type": "string"}, {"type": "number"}, {"type": "integer"}, {"type": "boolean"}

DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "get_mission_briefing",
        "description": "Spoiler-free prep for a mission or job type: weapons, companion, vehicle, things that can be missed.",
        "parameters": _obj({"mission_name": {**_STR, "description": "Mission name or job type as shown on screen."}}, ["mission_name"]),
    },
    {
        "name": "get_nearby_collectibles",
        "description": "Unchecked collectibles and points of interest near the player. Leave zone, x and y empty to use the live position.",
        "parameters": _obj(
            {
                "zone": {**_STR, "description": "Neighborhood name. Optional."},
                "x": {**_NUM, "description": "Map grid x. Optional."},
                "y": {**_NUM, "description": "Map grid y. Optional."},
                "radius": {**_NUM, "description": "Search radius in map units. Default 350."},
            }
        ),
    },
    {
        "name": "mark_collectible_found",
        "description": "Check an item off the 100 percent tracker. Use item_id 'last' for the item most recently offered.",
        "parameters": _obj({"item_id": {**_STR, "description": "Item id from the knowledge base, or 'last'."}}, ["item_id"]),
    },
    {
        "name": "get_criminal_profile",
        "description": "What police have on the player right now: ID flags (face, outfit, weapon, vehicle), unbanked cash, active vehicle.",
        "parameters": _obj({}),
    },
    {
        "name": "update_criminal_profile",
        "description": "Record changes to the player's profile. Only send the fields that changed.",
        "parameters": _obj(
            {
                "unbanked_cash": {**_INT, "description": "Cash on hand that is not banked."},
                "cash_warning_threshold": {**_INT, "description": "Warn when unbanked cash reaches this amount."},
                "face_identified": _BOOL,
                "outfit_identified": _BOOL,
                "weapon_identified": _BOOL,
                "vehicle_identified": _BOOL,
                "active_vehicle": {**_STR, "description": "The vehicle the player is driving."},
            }
        ),
    },
    {
        "name": "get_trunk_inventory",
        "description": "What is stashed in a vehicle's trunk. Leave vehicle_name empty to list every stash.",
        "parameters": _obj({"vehicle_name": _STR}),
    },
    {
        "name": "update_trunk_inventory",
        "description": "Replace the list of items stashed in a vehicle's trunk.",
        "parameters": _obj({"vehicle_name": _STR, "items": {"type": "array", "items": _STR}}, ["vehicle_name", "items"]),
    },
    {
        "name": "search_leonida_kb",
        "description": "Full text search of the local Leonida knowledge base: collectibles, mission prep, tips, weapons, vehicles, places.",
        "parameters": _obj(
            {
                "query": _STR,
                "category": {**_STR, "description": "Optional filter such as tip, weapon, vehicle, mission, collectible_card, stunt_jump, wildlife."},
            },
            ["query"],
        ),
    },
    {
        "name": "trigger_instant_clip",
        "description": "Save the last 60 seconds of gameplay to the Clip Vault. Use when the player says 'clip that'.",
        "parameters": _obj({"label": {**_STR, "description": "Two to five words describing the moment."}}, ["label"]),
    },
    {
        "name": "set_room_lighting",
        "description": "Set the room lights to a scene, or 'auto' to hand control back to the game state.",
        "parameters": _obj({"scene": {**_STR, "enum": [*MANUAL_SCENES, "auto"]}}, ["scene"]),
    },
    {
        "name": "hold_routine_tips",
        "description": "Stop routine tips and offers for a while. Use when the player says 'not now' or is clearly busy. Urgent police and money warnings still come through.",
        "parameters": _obj({"minutes": {**_NUM, "description": "How long to hold. Default 10."}}),
    },
    {
        "name": "get_sitrep",
        "description": "One snapshot of the current situation: location, wanted level, police ID flags, unbanked cash, nearby unchecked count, held tips.",
        "parameters": _obj({}),
    },
]


def _slim(item: dict[str, Any]) -> dict[str, Any]:
    keep = ("id", "name", "category", "region", "zone", "notes", "distance", "where", "verified", "found")
    out = {k: item[k] for k in keep if item.get(k) not in (None, "")}
    out["verified"] = bool(item.get("verified"))
    return out


class ToolRouter:
    def __init__(self, kb: KnowledgeBase, services: ToolServices, units_per_block: float = 100.0):
        self.kb = kb
        self.services = services
        self.units_per_block = units_per_block
        self._handlers: dict[str, Callable[..., Awaitable[dict[str, Any]]]] = {
            "get_mission_briefing": self.get_mission_briefing,
            "get_nearby_collectibles": self.get_nearby_collectibles,
            "mark_collectible_found": self.mark_collectible_found,
            "get_criminal_profile": self.get_criminal_profile,
            "update_criminal_profile": self.update_criminal_profile,
            "get_trunk_inventory": self.get_trunk_inventory,
            "update_trunk_inventory": self.update_trunk_inventory,
            "search_leonida_kb": self.search_leonida_kb,
            "trigger_instant_clip": self.trigger_instant_clip,
            "set_room_lighting": self.set_room_lighting,
            "hold_routine_tips": self.hold_routine_tips,
            "get_sitrep": self.get_sitrep,
        }

    @staticmethod
    def declarations() -> list[dict[str, Any]]:
        return DECLARATIONS

    @property
    def names(self) -> list[str]:
        return list(self._handlers)

    async def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run one tool. Never raises: a failure comes back as {"ok": False, "error": ...}."""
        handler = self._handlers.get(name)
        if handler is None:
            return {"ok": False, "error": f"Unknown tool: {name}"}
        try:
            result = await handler(**(args or {}))
        except TypeError as exc:
            return {"ok": False, "error": f"Bad arguments for {name}: {exc}"}
        except Exception as exc:  # noqa: BLE001 - the voice session must survive a tool failure
            log.exception("Tool %s failed", name)
            return {"ok": False, "error": str(exc)}
        await self.services.broadcast("tool", {"name": name, "args": args or {}, "ok": bool(result.get("ok", True))})
        return result

    # ------------------------------------------------------------- missions
    async def get_mission_briefing(self, mission_name: str) -> dict[str, Any]:
        brief = self.kb.mission_briefing(mission_name)
        if not brief:
            return {"ok": False, "error": "Nothing on file for that mission.", "known_missions": [m["mission_name"] for m in self.kb.missions()][:12]}
        fields = ("mission_name", "recommended_weapons", "recommended_companion", "vehicle_advice", "missable_warnings", "prep_notes")
        return {"ok": True, "briefing": {k: brief.get(k, "") for k in fields}, "spoiler_policy": "prep only, never plot"}

    # --------------------------------------------------------- collectibles
    async def get_nearby_collectibles(
        self, zone: str | None = None, x: float | None = None, y: float | None = None, radius: float = 350
    ) -> dict[str, Any]:
        here = self.services.position()
        live = zone is None and x is None and y is None
        if live:
            zone, x, y = here.get("zone") or None, here.get("x"), here.get("y")
        items = self.kb.nearby(zone=zone, x=x, y=y, radius=float(radius or 350), limit=12)
        out = []
        for item in items:
            row = dict(item)
            if live and x is not None and y is not None and item.get("x") is not None and item.get("y") is not None:
                row["where"] = relative_callout(x, y, here.get("heading"), item["x"], item["y"], self.units_per_block)["phrase"]
            out.append(_slim(row))
        return {
            "ok": True,
            "zone": zone or "",
            "position_known": x is not None and y is not None,
            "count": len(out),
            "items": out,
            "note": "Entries with verified false are starter samples. Say so if you rely on one." if any(not i["verified"] for i in out) else "",
        }

    async def mark_collectible_found(self, item_id: str) -> dict[str, Any]:
        target = str(item_id).strip()
        if target.lower() in ("last", "latest", "that", "it"):
            target = self.services.last_offer_item() or ""
            if not target:
                return {"ok": False, "error": "No recent offer to check off. Ask which item."}
        item = self.kb.set_found(target, True)
        if item is None:
            match = self.kb.match_item_by_name(target, cutoff=0.6)
            item = self.kb.set_found(match["id"], True) if match else None
        if item is None:
            return {"ok": False, "error": f"No item with id or name '{item_id}'."}
        self.services.item_resolved(item["id"])
        stats = self.kb.stats()
        await self.services.broadcast("item", {"item": item, "stats": stats})
        return {"ok": True, "item": _slim(item), "progress": {"found": stats["found"], "total": stats["total"], "percent": stats["percent"]}}

    # -------------------------------------------------------------- profile
    async def get_criminal_profile(self) -> dict[str, Any]:
        profile = self.kb.get_profile()
        flags = profile["id_flags"]
        return {
            "ok": True,
            "identified": [k for k in FLAG_KEYS if flags.get(k)],
            "not_identified": [k for k in FLAG_KEYS if not flags.get(k)],
            "unbanked_cash": profile["unbanked_cash"],
            "cash_warning_threshold": profile["cash_warning_threshold"],
            "cash_over_threshold": profile["cash_over_threshold"],
            "active_vehicle": profile["active_vehicle"],
            "wanted_level": profile["wanted_level"],
        }

    async def update_criminal_profile(
        self,
        unbanked_cash: int | None = None,
        cash_warning_threshold: int | None = None,
        face_identified: bool | None = None,
        outfit_identified: bool | None = None,
        weapon_identified: bool | None = None,
        vehicle_identified: bool | None = None,
        active_vehicle: str | None = None,
        id_flags: dict[str, bool] | None = None,
    ) -> dict[str, Any]:
        flags = {
            "face": face_identified, "outfit": outfit_identified,
            "weapon": weapon_identified, "vehicle": vehicle_identified,
        }
        flags = {k: v for k, v in {**(id_flags or {}), **flags}.items() if v is not None}
        profile = self.kb.update_profile(
            unbanked_cash=unbanked_cash,
            cash_warning_threshold=cash_warning_threshold,
            id_flags=flags or None,
            active_vehicle=active_vehicle,
        )
        await self.services.broadcast("profile", profile)
        return {"ok": True, "profile": profile}

    # ---------------------------------------------------------------- trunk
    async def get_trunk_inventory(self, vehicle_name: str | None = None) -> dict[str, Any]:
        stashes = self.kb.get_trunk(vehicle_name or None)
        if vehicle_name and not stashes:
            return {"ok": True, "vehicle_name": vehicle_name, "items": [], "note": "Nothing logged for that vehicle."}
        return {"ok": True, "stashes": stashes}

    async def update_trunk_inventory(self, vehicle_name: str, items: list[str]) -> dict[str, Any]:
        if not str(vehicle_name).strip():
            return {"ok": False, "error": "Which vehicle?"}
        if isinstance(items, str):
            items = [part.strip() for part in items.split(",")]
        stash = self.kb.update_trunk(vehicle_name, list(items or []))
        await self.services.broadcast("trunk", self.kb.get_trunk())
        return {"ok": True, "stash": stash}

    # --------------------------------------------------------------- search
    async def search_leonida_kb(self, query: str, category: str | None = None) -> dict[str, Any]:
        cat = None
        if category:
            cat = normalize_category(category) if normalize_category(category) in CATEGORIES and normalize_category(category) != "other" else str(category).strip().lower()
        hits = self.kb.search(query, category=cat, limit=6)
        if not hits and cat:
            hits = self.kb.search(query, limit=6)
        results = []
        for hit in hits:
            entry = {"type": hit["ref_type"], "category": hit["category"], "title": hit["title"], "snippet": hit["snippet"]}
            if hit["ref_type"] == "item":
                entry["id"] = hit["ref_id"]
            results.append(entry)
        return {"ok": True, "count": len(results), "results": results, "note": "" if results else "Nothing on file."}

    # ----------------------------------------------------------- clip, room
    async def trigger_instant_clip(self, label: str = "clip") -> dict[str, Any]:
        return await self.services.save_clip(str(label or "clip")[:60], "voice")

    async def set_room_lighting(self, scene: str) -> dict[str, Any]:
        scene = str(scene).strip().lower().replace(" ", "_")
        if scene not in (*MANUAL_SCENES, "auto"):
            return {"ok": False, "error": f"Unknown scene. Choose one of: {', '.join([*MANUAL_SCENES, 'auto'])}."}
        return await self.services.set_lighting(scene)

    async def hold_routine_tips(self, minutes: float = 10) -> dict[str, Any]:
        held = self.services.hold_tips(float(minutes or 10))
        return {"ok": True, "held_minutes": held, "note": "Urgent warnings still come through."}

    async def get_sitrep(self) -> dict[str, Any]:
        return {"ok": True, **self.services.sitrep()}

