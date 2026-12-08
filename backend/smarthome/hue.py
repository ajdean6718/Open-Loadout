"""Philips Hue adapter: talks straight to the bridge on the LAN (API v2, no cloud).

The bridge serves HTTPS with a certificate signed by Signify's private CA for
the bridge ID, not for its IP address, so normal verification cannot pass on a
home network. We skip verification for this one local device only.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp

from .scenes import LightState

log = logging.getLogger("overwatch.hue")
DISCOVERY_URL = "https://discovery.meethue.com"
TIMEOUT = aiohttp.ClientTimeout(total=5)


def rgb_to_xy(rgb: tuple[int, int, int]) -> tuple[float, float]:
    """sRGB to CIE xy, the color space Hue lights use."""

    def lin(c: int) -> float:
        v = c / 255.0
        return ((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92

    r, g, b = (lin(c) for c in rgb)
    x = r * 0.4124 + g * 0.3576 + b * 0.1805
    y = r * 0.2126 + g * 0.7152 + b * 0.0722
    z = r * 0.0193 + g * 0.1192 + b * 0.9505
    total = x + y + z
    if total == 0:
        return 0.3127, 0.3290
    return round(x / total, 4), round(y / total, 4)


async def discover_bridges() -> list[dict[str, str]]:
    """Find bridges on this network through Philips' discovery service."""
    try:
        async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
            async with session.get(DISCOVERY_URL) as response:
                data = await response.json(content_type=None)
        return [{"id": b.get("id", ""), "ip": b.get("internalipaddress", "")} for b in data if b.get("internalipaddress")]
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
        log.info("Hue discovery failed: %s", exc)
        return []


async def pair_bridge(ip: str, device: str = "overwatch#mac") -> dict[str, Any]:
    """Ask the bridge for an app key. The round link button must have been pressed in the last 30 seconds."""
    try:
        async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
            async with session.post(
                f"https://{ip}/api", json={"devicetype": device, "generateclientkey": True}, ssl=False
            ) as response:
                data = await response.json(content_type=None)
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
        return {"ok": False, "error": f"Could not reach a bridge at {ip}: {exc}"}
    entry = data[0] if isinstance(data, list) and data else {}
    if "success" in entry:
        return {"ok": True, "app_key": entry["success"]["username"], "ip": ip}
    error = entry.get("error", {})
    if error.get("type") == 101:
        return {"ok": False, "needs_button": True, "error": "Press the round button on top of the bridge, then try again."}
    return {"ok": False, "error": error.get("description", "The bridge refused the request.")}


class HueAdapter:
    name = "hue"

    def __init__(self, ip: str, app_key: str, group_id: str | None = None):
        self.ip, self.app_key, self.group_id = ip, app_key, group_id
        self._session: aiohttp.ClientSession | None = None
        self._snapshot: list[dict[str, Any]] | None = None
        self.error: str | None = None

    async def _client(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                timeout=TIMEOUT, headers={"hue-application-key": self.app_key}, connector=aiohttp.TCPConnector(ssl=False)
            )
        return self._session

    async def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        session = await self._client()
        try:
            async with session.request(method, f"https://{self.ip}/clip/v2/resource/{path}", json=body) as response:
                data = await response.json(content_type=None)
                if response.status >= 400:
                    self.error = f"bridge answered {response.status}"
                    return {"errors": data.get("errors", []), "data": []}
                self.error = None
                return data
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
            self.error = str(exc)
            return {"errors": [{"description": str(exc)}], "data": []}

    async def rooms(self) -> list[dict[str, str]]:
        """Rooms and zones with the grouped_light id that controls each one."""
        out: list[dict[str, str]] = []
        for kind in ("room", "zone"):
            for entry in (await self._request("GET", kind)).get("data", []):
                group = next((s["rid"] for s in entry.get("services", []) if s.get("rtype") == "grouped_light"), None)
                if group:
                    out.append({"group_id": group, "name": entry.get("metadata", {}).get("name", kind), "kind": kind, "id": entry["id"]})
        return out

    async def _room_lights(self) -> list[dict[str, Any]]:
        """Light resources that belong to the selected group."""
        lights = (await self._request("GET", "light")).get("data", [])
        if not self.group_id:
            return lights
        members: set[str] = set()
        for kind in ("room", "zone"):
            for entry in (await self._request("GET", kind)).get("data", []):
                if any(s.get("rid") == self.group_id for s in entry.get("services", [])):
                    members.update(child["rid"] for child in entry.get("children", []))
        return [light for light in lights if light["id"] in members or light.get("owner", {}).get("rid") in members] or lights

    async def remember_room(self) -> None:
        """Snapshot the room once, before the first scene, so idle can restore it."""
        if self._snapshot is not None:
            return
        snapshot = []
        for light in await self._room_lights():
            state: dict[str, Any] = {"on": {"on": light.get("on", {}).get("on", False)}}
            if "dimming" in light:
                state["dimming"] = {"brightness": light["dimming"].get("brightness", 50)}
            mirek = (light.get("color_temperature") or {}).get("mirek")
            if mirek:
                state["color_temperature"] = {"mirek": mirek}
            elif "color" in light:
                state["color"] = {"xy": light["color"].get("xy", {"x": 0.44, "y": 0.4})}
            snapshot.append({"id": light["id"], "state": state})
        self._snapshot = snapshot

    async def apply(self, state: LightState) -> None:
        await self.remember_room()
        x, y = rgb_to_xy(state.rgb)
        body = {
            "on": {"on": state.on},
            "dimming": {"brightness": max(1.0, min(100.0, state.brightness))},
            "color": {"xy": {"x": x, "y": y}},
            "dynamics": {"duration": state.transition_ms},
        }
        if self.group_id:
            await self._request("PUT", f"grouped_light/{self.group_id}", body)
        else:
            for light in await self._room_lights():
                await self._request("PUT", f"light/{light['id']}", body)
                await asyncio.sleep(0.1)  # stay under the bridge's rate limit

    async def restore(self) -> None:
        snapshot, self._snapshot = self._snapshot, None
        for entry in snapshot or []:
            await self._request("PUT", f"light/{entry['id']}", {**entry["state"], "dynamics": {"duration": 1500}})
            await asyncio.sleep(0.1)

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    def status(self) -> dict[str, Any]:
        return {"adapter": self.name, "connected": self.error is None, "ip": self.ip, "group_id": self.group_id, "error": self.error}
