"""Stage 1 location awareness: turn street and zone popup text into a known zone."""

from __future__ import annotations

import difflib
import math
from dataclasses import dataclass
from typing import Any

from .hud import normalize_text


def _title(text: str) -> str:
    """Title case that leaves words starting with a digit alone ("8th", not "8Th")."""
    return " ".join(w.lower() if w[:1].isdigit() else w.capitalize() for w in text.split())


@dataclass
class ZoneRead:
    zone: str
    region: str
    street: str
    known: bool          # True when the zone matched the knowledge base
    x: float | None = None
    y: float | None = None


class ZoneResolver:
    """Fuzzy-matches OCR lines against zone names and aliases from the knowledge base."""

    def __init__(self, zone_names: dict[str, dict[str, Any]]):
        self.reload(zone_names)

    def reload(self, zone_names: dict[str, dict[str, Any]]) -> None:
        self._names = {normalize_text(k): v for k, v in zone_names.items() if normalize_text(k)}
        self._keys = list(self._names)

    def resolve(self, lines: list[str]) -> ZoneRead | None:
        cleaned = [normalize_text(line) for line in lines]
        cleaned = [c for c in cleaned if len(c) >= 3]
        if not cleaned:
            return None
        best: tuple[float, str, int] | None = None  # score, key, line index
        candidates = list(enumerate(cleaned)) + [(-1, " ".join(cleaned))]
        for index, text in candidates:
            if text in self._names:
                best = (1.0, text, index)
                break
            for key in self._keys:
                if len(key) >= 5 and key in text:
                    score = 0.95
                else:
                    score = difflib.SequenceMatcher(None, key, text).ratio()
                if score >= 0.8 and (best is None or score > best[0]):
                    best = (score, key, index)
        if best is not None:
            row = self._names[best[1]]
            street = next((c for i, c in enumerate(cleaned) if i != best[2] and c != best[1]), "")
            return ZoneRead(row["name"], row.get("region") or "", _title(street), True, row.get("x"), row.get("y"))
        # Unknown text: treat the last line as an unlisted zone so the app still
        # follows you through areas the knowledge base has not heard of yet.
        zone = cleaned[-1]
        if len(zone) < 4 or sum(ch.isalpha() for ch in zone) < len(zone) * 0.7:
            return None
        street = cleaned[0] if len(cleaned) > 1 else ""
        return ZoneRead(_title(zone), "", _title(street), False)


def relative_callout(
    px: float, py: float, heading: float | None, ix: float, iy: float, units_per_block: float = 100.0
) -> dict[str, Any]:
    """Describe where an item is relative to the player.

    Coordinates use the app grid (x east, y south). Heading is degrees clockwise
    from north. Returns distance, a direction word and a ready-made phrase.
    """
    dx, dy = ix - px, iy - py
    distance = math.hypot(dx, dy)
    bearing = math.degrees(math.atan2(dx, -dy)) % 360  # 0 = north
    blocks = distance / max(units_per_block, 1.0)
    if blocks < 0.75:
        how_far = "right here"
    elif blocks < 1.5:
        how_far = "one block"
    else:
        how_far = f"{_number_word(round(blocks))} blocks"
    if heading is None:
        compass = ("north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest")
        direction = compass[int((bearing + 22.5) // 45) % 8]
        phrase = how_far if how_far == "right here" else f"{how_far} {direction}"
        return {"distance": round(distance, 1), "blocks": round(blocks, 1), "direction": direction, "phrase": phrase}
    relative = (bearing - heading + 540) % 360 - 180  # -180..180, negative = left
    if abs(relative) <= 20:
        direction = "ahead"
    elif abs(relative) <= 70:
        direction = "ahead on your right" if relative > 0 else "ahead on your left"
    elif abs(relative) <= 115:
        direction = "on your right" if relative > 0 else "on your left"
    else:
        direction = "behind you"
    phrase = how_far if how_far == "right here" else f"{how_far} {direction}"
    return {
        "distance": round(distance, 1),
        "blocks": round(blocks, 1),
        "direction": direction,
        "relative_bearing": round(relative, 1),
        "phrase": phrase,
    }


def _number_word(n: int) -> str:
    words = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
    return words[n] if 0 <= n < len(words) else str(n)
