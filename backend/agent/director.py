"""CommsDirector: decides when the handler speaks.

The rule that makes the co-pilot bearable over a long session: it has a hold
queue. Police and money risks ("priority") go out at once. Everything else
waits for a lull (no wanted level, not paused, a gap since the last callout)
and is released one item at a time. Offers tied to a place are dropped when
you leave that place, and nothing is offered twice.
"""

from __future__ import annotations

import itertools
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

PRIORITY, ADVISORY, OFFER = "priority", "advisory", "offer"
_ORDER = {PRIORITY: 0, ADVISORY: 1, OFFER: 2}


@dataclass
class Callout:
    id: int
    kind: str                 # wanted | cash | collectible | zone | mission | clean | system
    priority: str             # priority | advisory | offer
    text: str                 # the line the handler says
    key: str                  # dedupe key
    zone: str = ""
    item_id: str | None = None
    created: float = 0.0
    expires: float = 0.0
    zone_bound: bool = False
    spoken: bool = True       # False when it was only shown on the deck
    live: bool = False        # True when the wording depends on position and is rebuilt at release
    released_at: float | None = None
    wall_time: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for private in ("created", "expires", "released_at", "key", "zone_bound", "live"):
            data.pop(private, None)
        return data


class CommsDirector:
    MIN_GAP = 12.0            # seconds of quiet before an advisory
    OFFER_GAP = 30.0          # seconds of quiet before an optional offer
    AFTER_HEAT = 6.0          # wait this long after a wanted level clears
    ADVISORY_MAX_HOLD = 60.0  # after this an advisory is shown silently instead
    SNOOZE_SECONDS = 600.0
    PIN_SECONDS = 90.0        # how long a released callout stays pinned on the deck

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.proactive = True
        self._ids = itertools.count(1)
        self._held: list[Callout] = []
        self._pinned: list[Callout] = []
        self._seen: dict[str, float] = {}       # key -> last time it was queued
        self._last_release = -1e9
        self._heat_ended = -1e9
        self._had_heat = False
        self._snoozed_until = 0.0
        self.last_offer_item: str | None = None
        self.now_line: Callout | None = None
        # Called at release for "live" callouts. Returns fresh wording, or None to drop it.
        self.refresher: Callable[[Callout], str | None] | None = None

    # ---------------------------------------------------------------- intake
    def submit(
        self,
        kind: str,
        priority: str,
        text: str,
        key: str,
        *,
        zone: str = "",
        item_id: str | None = None,
        ttl: float = 150.0,
        zone_bound: bool = False,
        repeat_after: float | None = None,
        live: bool = False,
    ) -> Callout | None:
        """Queue a callout. Returns None when the same key was already handled recently."""
        now = self.clock()
        last = self._seen.get(key)
        if last is not None and (repeat_after is None or now - last < repeat_after):
            return None
        self._seen[key] = now
        callout = Callout(
            id=next(self._ids), kind=kind, priority=priority, text=text, key=key, zone=zone,
            item_id=item_id, created=now, expires=now + ttl, zone_bound=zone_bound, live=live,
        )
        self._held.append(callout)
        self._held.sort(key=lambda c: (_ORDER[c.priority], c.created))
        return callout

    def seen(self, key: str) -> bool:
        return key in self._seen

    def has_held(self, kind: str) -> bool:
        return any(c.kind == kind for c in self._held)

    def rearm(self, key: str) -> None:
        """Allow a key to fire again (for example the cash warning after you bank)."""
        self._seen.pop(key, None)

    def snooze(self, seconds: float | None = None) -> float:
        self._snoozed_until = self.clock() + (self.SNOOZE_SECONDS if seconds is None else seconds)
        return self._snoozed_until

    def unsnooze(self) -> None:
        self._snoozed_until = 0.0

    @property
    def snoozed(self) -> bool:
        return self.clock() < self._snoozed_until

    def dismiss(self, callout_id: int) -> bool:
        before = len(self._pinned) + len(self._held)
        self._pinned = [c for c in self._pinned if c.id != callout_id]
        self._held = [c for c in self._held if c.id != callout_id]
        if self.now_line and self.now_line.id == callout_id:
            self.now_line = None
        return len(self._pinned) + len(self._held) != before

    def resolve_item(self, item_id: str) -> None:
        """An item was checked off: drop anything still pointing at it."""
        self._held = [c for c in self._held if c.item_id != item_id]
        self._pinned = [c for c in self._pinned if c.item_id != item_id]
        if self.now_line and self.now_line.item_id == item_id:
            self.now_line = None

    # ------------------------------------------------------------------ tick
    def tick(self, wanted_level: int, paused: bool, zone: str) -> tuple[list[Callout], list[Callout]]:
        """Advance the queue. Returns (released callouts, expired callouts)."""
        now = self.clock()
        if wanted_level > 0:
            self._had_heat = True
        elif self._had_heat:
            self._had_heat, self._heat_ended = False, now

        expired = [c for c in self._held if now >= c.expires or (c.zone_bound and zone and c.zone and c.zone != zone)]
        if expired:
            gone = {c.id for c in expired}
            self._held = [c for c in self._held if c.id not in gone]
        self._pinned = [c for c in self._pinned if now - (c.released_at or now) < self.PIN_SECONDS]
        if self.now_line and now - (self.now_line.released_at or now) >= 20.0:
            self.now_line = None

        released: list[Callout] = []
        for callout in [c for c in self._held if c.priority == PRIORITY]:
            released.append(self._release(callout, now, spoken=self.proactive))
        lull = (
            wanted_level == 0
            and not paused
            and not self.snoozed
            and now - self._last_release >= self.MIN_GAP
            and now - self._heat_ended >= self.AFTER_HEAT
        )
        if lull and not released:
            while self._held:
                callout = self._held[0]
                if callout.priority == OFFER and now - self._last_release < self.OFFER_GAP:
                    break
                if callout.live and self.refresher is not None:
                    text = self.refresher(callout)
                    if text is None:      # no longer true (you drove away, or it was checked off)
                        self._held.pop(0)
                        expired.append(callout)
                        continue
                    callout.text = text
                released.append(self._release(callout, now, spoken=self.proactive))
                break
        elif not released:
            for callout in [c for c in self._held if c.priority == ADVISORY and now - c.created >= self.ADVISORY_MAX_HOLD]:
                released.append(self._release(callout, now, spoken=False, gap=False))  # show it, do not interrupt
        return released, expired

    def _release(self, callout: Callout, now: float, spoken: bool, gap: bool = True) -> Callout:
        self._held = [c for c in self._held if c.id != callout.id]
        callout.released_at, callout.spoken = now, spoken
        if gap:
            self._last_release = now
        self._pinned.insert(0, callout)
        del self._pinned[8:]
        self.now_line = callout
        if callout.item_id:
            self.last_offer_item = callout.item_id
        return callout

    # ---------------------------------------------------------------- output
    def snapshot(self) -> dict[str, Any]:
        now = self.clock()
        return {
            "now": self.now_line.to_dict() if self.now_line else None,
            "held": [c.to_dict() for c in self._held],
            "pinned": [c.to_dict() for c in self._pinned],
            "snoozed_for": max(0, round(self._snoozed_until - now)),
            "proactive": self.proactive,
        }
