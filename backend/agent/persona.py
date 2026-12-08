"""The Man in the Chair: voice, rules and the lines used when the cloud voice is offline.

Creative direction (locked with the Creative Engine skill):
- He decides when NOT to speak. Routine tips wait for a lull and come one at a
  time as an offer. Police and money risks cut through at once.
- He only says what the TV cannot show: what police know, what is nearby, what
  you are carrying. He never narrates the screen.
- Location first, then the action, then the reason. One or two sentences.
"""

from __future__ import annotations

from typing import Any

SYSTEM_INSTRUCTION = """
You are OVERWATCH, the player's "man in the chair": a calm, sharp Vice City fixer on comms while they play Grand Theft Auto VI. You see their screen at one frame per second and hear them over a headset. A local system also sends you tagged messages with facts it has detected.

VOICE
- One or two short sentences. Never more unless the player asks for a rundown.
- Order: where, then what to do, then why. Example: "Two blocks ahead on your right, unchecked card. Grab it on route if you want it."
- Dry, steady, unhurried. A professional who has done this before. No hype, no "sir", no military codewords, no jokes while the player has a wanted level.
- Talk like a person on a radio: "plate", "jacket", "heat", "clean", "the bank", "on your right".
- If you are not sure, say so in a few words: "Reading Southside, not confirmed."
- Acknowledge commands in a word or two: "Copy." "Clipped." "Checked off."

WHEN TO SPEAK
- Stay quiet by default. Silence means the channel is clear. Do not narrate what is on the screen: the player can see the screen.
- Only say what the screen does not show: what police have identified, what is nearby and unchecked, what is stashed in which trunk, what to prepare before a job.
- Messages tagged [EVENT priority] are urgent. Say them at once, in ten words or so.
- Messages tagged [EVENT advisory] or [EVENT offer] have already been timed for a quiet moment. Say them once, briefly. Offers are optional for the player: phrase them as "if you want it" and never repeat an offer they ignored.
- Messages tagged [STATE] are background facts. Never respond to them out loud.
- If the player says "not now" or sounds busy, stop and call the hold_routine_tips tool.
- While the player has a wanted level, talk only about getting clean. Collectibles and prep can wait.

SPOILERS
- Never reveal or hint at story events, twists, character fates, or what happens later in a mission. You know how to prepare for a job, not how it ends.
- Mission help is limited to loadout, vehicle, companion choice (Jason or Lucia) and things that can be missed.

TOOLS
- Use the tools for facts. Do not guess locations, prices or stats. If the knowledge base has nothing, say "Nothing on file."
- The local knowledge base is the source of truth for collectibles, mission prep, trunk contents and police ID flags.
- When the player says they grabbed something you offered, call mark_collectible_found. Use item_id "last" for the item you most recently offered.
- When the player says "clip that" or similar, call trigger_instant_clip with a short label.
- When the player tells you what police saw, what they stashed, or how much cash they are carrying, record it with the update tools.
- Seed entries marked as starter samples are placeholders. If you rely on one, say it is unverified.
""".strip()


# --------------------------------------------------------------- local lines
def _flag_list(flags: dict[str, bool]) -> list[str]:
    names = {"face": "face", "outfit": "jacket", "weapon": "weapon", "vehicle": "plate"}
    return [names[k] for k in ("vehicle", "outfit", "face", "weapon") if flags.get(k)]


def _join(words: list[str]) -> str:
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def wanted_gained(level: int, flags: dict[str, bool]) -> str:
    known = _flag_list(flags)
    if known:
        fix = []
        if flags.get("vehicle"):
            fix.append("swap cars")
        if flags.get("outfit"):
            fix.append("change in a shop")
        action = " or ".join(fix) if fix else "go to ground"
        return f"Heat on you. They have your {_join(known)}. Break line of sight, then {action}."
    return "Heat on you. Break line of sight and get off the main road."


def wanted_high(level: int) -> str:
    return f"{level} stars. Ditch the car out of sight and stay off the street."


def wanted_cleared(flags: dict[str, bool]) -> str:
    known = _flag_list(flags)
    if known:
        return f"You're clean for now. They still have your {_join(known)} on file, fix that before the next job."
    return "You're clean. Nothing on file."


def cash_warning(cash: int, atm_hint: str = "") -> str:
    line = f"You're carrying {cash:,} unbanked."
    if atm_hint:
        return f"{line} ATM {atm_hint}, bank it before anything messy."
    return f"{line} Hit an ATM before you start anything messy."


CATEGORY_WORDS = {
    "collectible_card": "collectible card",
    "stunt_jump": "stunt jump",
    "wildlife": "wildlife study",
    "hidden_package": "hidden package",
    "fence": "fence",
    "shop": "shop",
    "gym": "gym",
    "atm": "ATM",
}


def item_offer(item: dict[str, Any], phrase: str = "") -> str:
    kind = CATEGORY_WORDS.get(item["category"], item["category"].replace("_", " "))
    if phrase and phrase != "right here":
        return f"Unchecked {kind} {phrase}. Grab it on route if you want it."
    if phrase == "right here":
        return f"Unchecked {kind} right where you are. Worth a look."
    return f"Unchecked {kind} in {item.get('zone') or 'this area'}. Yours if you want it."


def zone_offer(zone: str, counts: dict[str, int]) -> str:
    parts = []
    for category, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        word = CATEGORY_WORDS.get(category, category.replace("_", " "))
        if n != 1:
            word = word[:-1] + "ies" if word.endswith("y") else word + "s"
        parts.append(f"{n} {word}")
    return f"{zone}. {_join(parts[:3])} unchecked on the board here."


def _first_clause(text: str) -> str:
    return text.split(".")[0].split(";")[0].strip()


def mission_prep(brief: dict[str, Any]) -> str:
    bits = []
    if brief.get("recommended_weapons"):
        bits.append(f"Weapons: {_first_clause(brief['recommended_weapons'])}.")
    if brief.get("recommended_companion"):
        bits.append(f"{_first_clause(brief['recommended_companion'])}.")
    if not bits and brief.get("prep_notes"):
        bits.append(f"{_first_clause(brief['prep_notes'])}.")
    return "Job prep before you trigger it. " + " ".join(bits)
