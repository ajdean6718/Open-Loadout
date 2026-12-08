"""Attention gating: urgent callouts go now, routine ones wait for a lull, offers are optional."""

from __future__ import annotations

import pytest

from backend.agent import ADVISORY, OFFER, PRIORITY, CommsDirector


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def director(clock) -> CommsDirector:
    return CommsDirector(clock)


def texts(callouts) -> list[str]:
    return [c.text for c in callouts]


def test_priority_speaks_at_once_even_during_heat(director):
    director.submit("wanted", PRIORITY, "Heat on you.", "wanted:1")
    released, _ = director.tick(wanted_level=2, paused=False, zone="Ocean Beach")
    assert texts(released) == ["Heat on you."] and released[0].spoken
    assert director.now_line.text == "Heat on you."


def test_routine_callouts_wait_out_the_chase_then_follow_the_quiet_gap(director, clock):
    director.tick(2, False, "Ocean Beach")
    director.submit("cash", ADVISORY, "Bank that cash.", "cash")
    director.submit("offer", OFFER, "Card nearby.", "item:1", item_id="1")
    for _ in range(5):
        clock.advance(2)
        assert director.tick(2, False, "Ocean Beach")[0] == [], "nothing routine during heat"

    clock.advance(1)
    assert director.tick(0, False, "Ocean Beach")[0] == [], "a breather right after the chase ends"

    clock.advance(director.AFTER_HEAT + 1)
    released, _ = director.tick(0, False, "Ocean Beach")
    assert texts(released) == ["Bank that cash."], "advisory outranks the optional offer"

    clock.advance(director.MIN_GAP + 1)
    assert director.tick(0, False, "Ocean Beach")[0] == [], "offers need a longer quiet stretch"
    clock.advance(director.OFFER_GAP)
    assert texts(director.tick(0, False, "Ocean Beach")[0]) == ["Card nearby."]
    assert director.last_offer_item == "1"


def test_pause_menu_holds_routine_callouts(director, clock):
    director.submit("cash", ADVISORY, "Bank that cash.", "cash")
    assert director.tick(0, True, "Ocean Beach")[0] == []
    assert len(director.tick(0, False, "Ocean Beach")[0]) == 1


def test_same_key_is_not_repeated_until_rearmed(director, clock):
    assert director.submit("offer", OFFER, "Card nearby.", "item:1") is not None
    assert director.submit("offer", OFFER, "Card nearby.", "item:1") is None
    clock.advance(4000)
    assert director.submit("offer", OFFER, "Card nearby.", "item:1") is None, "never nag about the same item"
    director.rearm("item:1")
    assert director.submit("offer", OFFER, "Card nearby.", "item:1") is not None


def test_repeat_after_allows_a_key_again_later(director, clock):
    assert director.submit("zone", OFFER, "Ocean Beach.", "zone:ob", repeat_after=1800)
    clock.advance(600)
    assert director.submit("zone", OFFER, "Ocean Beach.", "zone:ob", repeat_after=1800) is None
    clock.advance(1300)
    assert director.submit("zone", OFFER, "Ocean Beach.", "zone:ob", repeat_after=1800)


def test_not_now_snoozes_routine_but_never_heat(director, clock):
    director.submit("cash", ADVISORY, "Bank that cash.", "cash", ttl=3000)
    director.snooze()
    assert director.snoozed and director.tick(0, False, "Ocean Beach")[0] == []
    director.submit("wanted", PRIORITY, "Heat on you.", "wanted:1")
    assert texts(director.tick(1, False, "Ocean Beach")[0]) == ["Heat on you."]
    assert director.snapshot()["snoozed_for"] > 0
    director.unsnooze()
    assert not director.snoozed


def test_stale_offers_are_dropped_not_spoken(director, clock):
    director.snooze(1000)
    director.submit("offer", OFFER, "Card nearby.", "item:1", ttl=60)
    director.submit("offer", OFFER, "Stunt jump here.", "item:2", zone="Ocean Beach", zone_bound=True, ttl=900)
    clock.advance(61)
    released, expired = director.tick(0, False, "Ocean Beach")
    assert released == [] and texts(expired) == ["Card nearby."]
    released, expired = director.tick(0, False, "Little Cuba")
    assert released == [] and texts(expired) == ["Stunt jump here."], "left the zone, so the tip is no longer true"
    assert director.snapshot()["held"] == []


def test_long_held_advisory_is_shown_silently_instead_of_interrupting(director, clock):
    director.tick(3, False, "Ocean Beach")
    director.submit("cash", ADVISORY, "Bank that cash.", "cash", ttl=600)
    clock.advance(director.ADVISORY_MAX_HOLD + 1)
    released, _ = director.tick(3, False, "Ocean Beach")
    assert texts(released) == ["Bank that cash."] and released[0].spoken is False


def test_callouts_off_still_logs_but_does_not_speak(director):
    director.proactive = False
    director.submit("wanted", PRIORITY, "Heat on you.", "wanted:1")
    released, _ = director.tick(1, False, "Ocean Beach")
    assert released and released[0].spoken is False


def test_live_offers_are_refreshed_or_dropped_at_release(director, clock):
    director.refresher = lambda callout: None if callout.item_id == "gone" else "Card, one block ahead."
    director.submit("offer", OFFER, "Card somewhere.", "item:gone", item_id="gone", live=True, ttl=900)
    director.submit("offer", OFFER, "Card somewhere.", "item:near", item_id="near", live=True, ttl=900)
    released, expired = director.tick(0, False, "Ocean Beach")
    assert texts(released) == ["Card, one block ahead."]
    assert [c.item_id for c in expired] == ["gone"]


def test_checking_an_item_off_clears_its_callouts(director):
    director.submit("offer", OFFER, "Card nearby.", "item:1", item_id="1")
    director.tick(0, False, "Ocean Beach")
    assert director.snapshot()["now"]["item_id"] == "1"
    director.resolve_item("1")
    snap = director.snapshot()
    assert snap["now"] is None and snap["pinned"] == []


def test_dismiss_removes_a_held_callout(director):
    director.snooze()
    callout = director.submit("cash", ADVISORY, "Bank that cash.", "cash")
    assert director.has_held("cash")
    assert director.dismiss(callout.id) and not director.has_held("cash")
    assert not director.dismiss(999)
