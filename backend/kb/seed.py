"""Load the starter dataset into an empty knowledge base."""

from __future__ import annotations

from .db import KnowledgeBase
from .seed_data import DOCS, MISSIONS, REGIONS, ZONES, build_items


def seed(kb: KnowledgeBase, force: bool = False) -> dict[str, int]:
    """Seed regions, zones, items, missions and docs. Safe to run more than once."""
    if not force and not kb.is_empty():
        return {"seeded": 0}
    for slug, name, blurb in REGIONS:
        kb.upsert_region(slug, name, blurb)
    for name, region, aliases, x, y in ZONES:
        kb.upsert_zone(name, region, aliases, x, y)
    items = build_items()
    for item in items:
        kb.upsert_item(item, commit=False)
    for mission in MISSIONS:
        kb.upsert_mission({**mission, "source": "starter"}, commit=False)
    for title, category, body in DOCS:
        kb.upsert_doc(title, body, category, source="starter", commit=False)
    kb.conn.commit()
    kb.rebuild_index()
    return {
        "seeded": 1,
        "regions": len(REGIONS),
        "zones": len(ZONES),
        "items": len(items),
        "missions": len(MISSIONS),
        "docs": len(DOCS),
    }


def open_kb(path) -> KnowledgeBase:
    kb = KnowledgeBase(path)
    seed(kb)
    return kb
