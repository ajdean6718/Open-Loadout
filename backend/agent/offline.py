"""LocalHandler: the handler's brain when the cloud voice is offline.

No API key, no network, or Mock mode: typed commands still work. It matches a
small set of command phrases, runs the same tools the cloud voice uses, and
answers in the same clipped style. It does not understand free conversation;
anything it cannot match becomes a knowledge base search.
"""

from __future__ import annotations

import re
from typing import Any

from . import persona
from .tools import FLAG_KEYS, ToolRouter

_MONEY = re.compile(r"\$?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|grand|thousand)?", re.I)
_FLAG_WORDS = {
    "face": ("face", "mask"),
    "outfit": ("outfit", "jacket", "clothes", "clothing", "shirt"),
    "weapon": ("weapon", "gun", "piece"),
    "vehicle": ("vehicle", "car", "plate", "plates", "truck", "bike", "ride"),
}


def _money(text: str) -> int | None:
    match = _MONEY.search(text)
    if not match:
        return None
    value = float(match.group(1).replace(",", ""))
    if match.group(2):
        value *= 1000
    return int(value)


def _flags_in(text: str) -> list[str]:
    return [flag for flag, words in _FLAG_WORDS.items() if any(re.search(rf"\b{w}s?\b", text) for w in words)]


class LocalHandler:
    def __init__(self, tools: ToolRouter):
        self.tools = tools

    async def handle(self, text: str) -> str:
        """Return the handler's reply to one typed command."""
        raw = text.strip()
        t = re.sub(r"[^a-z0-9$,.' ]+", " ", raw.lower()).strip()
        if not t:
            return "Say again."

        if re.search(r"\b(clip|save) (that|it|this)\b|^clip\b", t):
            label = re.sub(r"^.*?\b(?:clip|save) (?:that|it|this)\b[ ,.]*(?:as|call it|label it)?", "", t).strip(" .") or "clip that"
            result = await self.tools.call("trigger_instant_clip", {"label": label})
            return "Clipped." if result.get("ok") else f"No clip. {result.get('error', '')}".strip()

        if re.search(r"\b(not now|quiet|shut up|later|hold (the )?tips|stop talking|go quiet)\b", t):
            minutes = _money(t) or 10
            await self.tools.call("hold_routine_tips", {"minutes": minutes})
            return f"Copy. Holding routine traffic for {minutes} minutes. Heat and money still come through."

        if re.search(r"\b(sitrep|status|situation|where am i|what'?s going on)\b", t):
            return self._sitrep_line((await self.tools.call("get_sitrep", {})))

        if re.search(r"\b(found|got|grabbed|picked up|collected) (it|that|one)\b|\bcheck (it|that) off\b", t):
            result = await self.tools.call("mark_collectible_found", {"item_id": "last"})
            if not result.get("ok"):
                return result.get("error", "Nothing to check off.")
            p = result["progress"]
            return f"Checked off: {result['item']['name']}. {p['found']} of {p['total']}."

        if re.search(r"\b(what do they (have|know)|am i (id|identified|made)|my profile|what have they got)\b", t):
            return self._profile_line(await self.tools.call("get_criminal_profile", {}))

        if re.search(r"\b(banked|deposited|cash is safe|i'?m clean on cash)\b", t):
            await self.tools.call("update_criminal_profile", {"unbanked_cash": 0})
            return "Copy. Cash is banked, zero on hand."

        if re.search(r"\b(cash|carrying|unbanked|on me)\b", t) and _money(t) is not None and "threshold" not in t and "warn" not in t:
            cash = _money(t)
            await self.tools.call("update_criminal_profile", {"unbanked_cash": cash})
            return f"Copy. {cash:,} unbanked on you."

        if re.search(r"\b(threshold|warn me at|warn at)\b", t) and _money(t) is not None:
            value = _money(t)
            await self.tools.call("update_criminal_profile", {"cash_warning_threshold": value})
            return f"Copy. I'll flag cash at {value:,}."

        cleared = re.search(r"\b(changed|swapped|switched|new|ditched|dumped|lost the|took off)\b", t)
        seen = re.search(r"\b(saw|seen|got|have|made|id'?d|identified|spotted|clocked)\b", t)
        flags = _flags_in(t)
        if flags and (cleared or seen) and "trunk" not in t:
            value = not cleared
            await self.tools.call("update_criminal_profile", {f"{f}_identified": value for f in flags})
            names = persona._join([{"vehicle": "plate", "outfit": "jacket"}.get(f, f) for f in flags])
            return f"Logged. They have your {names}." if value else f"Copy. Your {names} is clean on file."

        if "trunk" in t or "stash" in t:
            return await self._trunk(t)

        if re.search(r"\blights?\b", t):
            for scene in ("night_cruise", "wanted_chase", "pause_menu", "mission_passed", "idle", "auto"):
                if scene.replace("_", " ") in t or scene.split("_")[0] in t.split():
                    result = await self.tools.call("set_room_lighting", {"scene": scene})
                    return "Copy. Lights on auto." if scene == "auto" else f"Lights set: {scene.replace('_', ' ')}." if result.get("ok") else result.get("error", "No lights.")
            return "Which scene? Night cruise, wanted chase, pause menu, mission passed, idle or auto."

        if re.search(r"\b(nearby|near me|around here|close by|anything here|what'?s here)\b", t):
            result = await self.tools.call("get_nearby_collectibles", {})
            if not result.get("count"):
                return f"Nothing unchecked on the board in {result.get('zone') or 'this area'}."
            first = result["items"][0]
            where = first.get("where") or f"in {first.get('zone') or result.get('zone') or 'this area'}"
            extra = f" {result['count'] - 1} more after that." if result["count"] > 1 else ""
            return f"Closest unchecked: {first['name']}, {where}.{extra}"

        mission = re.search(r"\b(?:brief(?:ing)?(?: me)?(?: on| for)?|prep(?: me)?(?: for)?|mission)\b\s*(.*)", t)
        if mission and mission.group(1).strip():
            result = await self.tools.call("get_mission_briefing", {"mission_name": mission.group(1).strip()})
            if not result.get("ok"):
                return "Nothing on file for that job."
            b = result["briefing"]
            parts = [f"Weapons: {b['recommended_weapons']}" if b["recommended_weapons"] else "", f"Vehicle: {b['vehicle_advice']}" if b["vehicle_advice"] else "",
                     f"Watch for: {b['missable_warnings']}" if b["missable_warnings"] else ""]
            return f"{b['mission_name']}. " + " ".join(p.rstrip(".") + "." for p in parts if p)

        result = await self.tools.call("search_leonida_kb", {"query": raw})
        if result.get("count"):
            top = result["results"][0]
            snippet = re.sub(r"[\[\]]", "", top["snippet"]).strip()
            return f"{top['title']}: {snippet}"
        return "Nothing on file for that. Cloud voice is offline, so I only take the short commands right now."

    # ------------------------------------------------------------- helpers
    async def _trunk(self, t: str) -> str:
        put = re.search(r"\b(?:stash(?:ed)?|put|store[d]?|drop(?:ped)?|add(?:ed)?)\s+(.+?)\s+(?:in|into|to)\s+(?:the\s+)?(?:trunk of\s+)?(?:the\s+|my\s+)?(.+?)(?:'s)?(?:\s+trunk)?$", t)
        if put:
            things = [i.strip() for i in re.split(r",| and ", put.group(1)) if i.strip()]
            vehicle = re.sub(r"\btrunk\b", "", put.group(2)).strip() or "current vehicle"
            if vehicle in ("trunk", "it", "current vehicle", ""):
                vehicle = (await self.tools.call("get_criminal_profile", {})).get("active_vehicle") or ""
                if not vehicle:
                    return "Which vehicle? Tell me the car and I'll log it."
            current = await self.tools.call("get_trunk_inventory", {"vehicle_name": vehicle})
            existing = (current.get("stashes") or [{}])[0].get("items", []) if current.get("stashes") else []
            name = (current.get("stashes") or [{}])[0].get("vehicle_name", vehicle.title()) if current.get("stashes") else vehicle.title()
            stored = [re.sub(r"^(?:a|an|the|some|my)\s+", "", thing) for thing in things]  # "a rifle" is filed as "rifle"
            await self.tools.call("update_trunk_inventory", {"vehicle_name": name, "items": [*existing, *stored]})
            return f"Logged. {persona._join(things).capitalize()} in the {name}."
        named = re.search(r"\btrunk of (?:the |my )?(.+)$|\bin (?:the |my )?(.+?)(?:'s)? trunk", t)
        vehicle = next((g for g in (named.groups() if named else ()) if g), None)
        result = await self.tools.call("get_trunk_inventory", {"vehicle_name": vehicle} if vehicle else {})
        stashes = result.get("stashes") or []
        if not stashes:
            return "No trunk stashes on file."
        lines = [f"{s['vehicle_name']}: {persona._join(s['items']) if s['items'] else 'empty'}" for s in stashes[:3]]
        return ". ".join(lines) + "."

    @staticmethod
    def _profile_line(profile: dict[str, Any]) -> str:
        known = [{"vehicle": "plate", "outfit": "jacket"}.get(f, f) for f in FLAG_KEYS if f in profile.get("identified", [])]
        cash = profile.get("unbanked_cash", 0)
        cash_line = f" {cash:,} unbanked on you." if cash else ""
        if not known:
            return f"Nothing on file. You're clean.{cash_line}"
        return f"They have your {persona._join(known)}.{cash_line}"

    @staticmethod
    def _sitrep_line(s: dict[str, Any]) -> str:
        where = s.get("zone") or "Location not read yet"
        heat = f"{s.get('wanted_level', 0)} stars" if s.get("wanted_level") else "no heat"
        known = [{"vehicle": "plate", "outfit": "jacket"}.get(f, f) for f in s.get("identified", [])]
        ident = f"They have your {persona._join(known)}." if known else "Nothing on file."
        cash = f" {s['unbanked_cash']:,} unbanked." if s.get("unbanked_cash") else ""
        board = f" {s['nearby_unchecked']} unchecked nearby." if s.get("nearby_unchecked") else ""
        held = f" {s['held_tips']} held for later." if s.get("held_tips") else ""
        return f"{where}, {heat}. {ident}{cash}{board}{held}"
