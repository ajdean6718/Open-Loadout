#!/usr/bin/env python3
"""Pair OVERWATCH with a Philips Hue bridge from the terminal.

Usage:
    python scripts/pair_hue.py            find the bridge, pair, pick the room
    python scripts/pair_hue.py --ip 192.168.1.20
    python scripts/pair_hue.py --test     flash each scene once after pairing

The same steps are available without a terminal on the Setup screen.
The bridge key is saved in data/settings.json, which never leaves this Mac.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import get_settings  # noqa: E402
from backend.smarthome import hue  # noqa: E402
from backend.smarthome.scenes import SCENES  # noqa: E402


async def _find_ip(given: str | None) -> str | None:
    if given:
        return given
    print("Looking for a Hue bridge on this network...")
    bridges = await hue.discover_bridges()
    if not bridges:
        print("No bridge found. Find its address in the Hue app (Settings, My Hue system) and pass --ip.")
        return None
    if len(bridges) == 1:
        print(f"Found a bridge at {bridges[0]['ip']}.")
        return bridges[0]["ip"]
    for number, bridge in enumerate(bridges, 1):
        print(f"  {number}. {bridge['ip']}  ({bridge['id']})")
    choice = input("Which bridge? Type its number: ").strip()
    return bridges[int(choice) - 1]["ip"] if choice.isdigit() and 0 < int(choice) <= len(bridges) else None


async def _pair(ip: str, wait_seconds: int) -> str | None:
    print("Press the round button on top of the bridge now.")
    for _ in range(max(1, wait_seconds // 2)):
        result = await hue.pair_bridge(ip)
        if result.get("ok"):
            return result["app_key"]
        if not result.get("needs_button"):
            print(result.get("error", "Pairing failed."))
            return None
        await asyncio.sleep(2)
    print("Timed out waiting for the button. Run this again and press it within 30 seconds.")
    return None


async def _test(adapter: hue.HueAdapter) -> None:
    await adapter.remember_room()
    for name, scene in SCENES.items():
        print(f"Showing {name}...")
        for state in scene.steps[:2]:
            await adapter.apply(state)
            await asyncio.sleep(1.2)
    await adapter.restore()
    print("Lights restored.")


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    settings.ensure_dirs()
    paired = bool(settings.hue_bridge_ip and settings.hue_app_key and settings.hue_group_id)

    if args.test and paired and not args.ip:
        adapter = hue.HueAdapter(settings.hue_bridge_ip, settings.hue_app_key, settings.hue_group_id)
        try:
            await _test(adapter)
        finally:
            await adapter.close()
        return 0

    ip = await _find_ip(args.ip)
    if not ip:
        return 1
    key = await _pair(ip, args.wait)
    if not key:
        return 1
    settings.apply({"hue_bridge_ip": ip, "hue_app_key": key})
    print("Paired. The key is saved on this Mac.")

    adapter = hue.HueAdapter(ip, key)
    try:
        rooms = await adapter.rooms()
        if not rooms:
            print("Paired, but the bridge listed no rooms. Create a room in the Hue app, then run this again.")
            return 1
        for number, room in enumerate(rooms, 1):
            print(f"  {number}. {room['name']} ({room['kind']})")
        choice = input("Which room has the TV? Type its number: ").strip()
        if not (choice.isdigit() and 0 < int(choice) <= len(rooms)):
            print("No room chosen. Pick one later on the Setup screen.")
            return 1
        room = rooms[int(choice) - 1]
        settings.apply({"hue_group_id": room["group_id"], "hue_room_name": room["name"]})
        adapter.group_id = room["group_id"]
        print(f"Room set to {room['name']}.")
        if args.test:
            await _test(adapter)
    finally:
        await adapter.close()
    print("Done. Start OVERWATCH with ./start.sh and the lights will follow the game.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pair with a Philips Hue bridge.")
    parser.add_argument("--ip", help="bridge address, if automatic discovery does not find it")
    parser.add_argument("--wait", type=int, default=30, help="seconds to wait for the link button")
    parser.add_argument("--test", action="store_true", help="flash each scene once")
    args = parser.parse_args(argv)
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
