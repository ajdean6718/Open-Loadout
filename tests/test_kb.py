"""Knowledge base: seed data, FTS5 search, tracker, profile, trunk, clips and the bulk importer."""

from __future__ import annotations

import json

from backend.kb import importer
from backend.kb.seed import seed

REGIONS = {"Vice City", "Leonida Keys", "Grassrivers", "Port Gellhorn", "Ambrosia", "Mount Kalaga National Park"}


def test_seed_creates_the_six_regions(kb):
    assert {r["name"] for r in kb.regions()} == REGIONS
    stats = kb.stats()
    assert stats["total"] > 0 and stats["found"] == 0
    assert stats["counts"]["missions"] >= 1 and stats["counts"]["zones"] >= 6
    assert seed(kb) == {"seeded": 0}, "seeding twice must not duplicate rows"


def test_starter_rows_are_labeled_as_unverified_samples(kb):
    items = kb.list_items()["items"]
    assert items and all(i["source"] == "starter" and not i["verified"] for i in items)


def test_fts5_search_finds_items_missions_and_docs(kb):
    kb.upsert_doc("Losing a wanted level", "Break line of sight, then swap cars or change outfit in a shop.", "tip")
    kb.rebuild_index()
    hits = kb.search("line of sight")
    assert hits and any("wanted" in h["title"].lower() for h in hits)
    assert kb.search("") == []
    assert kb.search('"unbalanced quote AND (') is not None, "odd punctuation must not raise"
    mission = kb.missions()[0]["mission_name"]
    assert any(h["ref_type"] == "mission" for h in kb.search(mission))


def test_search_can_filter_by_category(kb):
    kb.upsert_doc("Fence prices", "Fences pay more for jewelry than electronics.", "economy")
    kb.rebuild_index()
    assert kb.search("jewelry", category="economy")
    assert kb.search("jewelry", category="mission") == []


def test_nearby_is_sorted_and_respects_radius(kb):
    anchor = next(i for i in kb.list_items()["items"] if i["x"] is not None)
    near = kb.nearby(anchor["zone"], anchor["x"], anchor["y"], radius=350)
    assert near and near[0]["id"] == anchor["id"]
    distances = [n["distance"] for n in near]
    assert distances == sorted(distances) and all(d <= 350 for d in distances)


def test_marking_found_updates_progress_and_nearby(kb):
    tracked = kb.stats()["tracked"]
    item = next(i for i in kb.list_items()["items"] if i["category"] in tracked)
    updated = kb.set_found(item["id"], True)
    assert updated["found"] and updated["found_at"]
    assert kb.stats()["found"] == 1
    assert item["id"] not in {n["id"] for n in kb.nearby(item["zone"], item["x"], item["y"], radius=350)}
    kb.set_found(item["id"], False)
    assert kb.stats()["found"] == 0
    assert kb.set_found("no-such-item", True) is None


def test_mission_briefing_matches_loosely(kb):
    name = kb.missions()[0]["mission_name"]
    assert kb.mission_briefing(name.lower())["mission_name"] == name
    assert kb.mission_briefing(name.split()[0])
    assert kb.mission_briefing("zzzz not a mission") is None


def test_criminal_profile_round_trip(kb):
    profile = kb.update_profile(id_flags={"vehicle": True}, unbanked_cash=7400, active_vehicle="Cavalcade")
    assert profile["id_flags"]["vehicle"] and not profile["id_flags"]["face"]
    assert profile["unbanked_cash"] == 7400 and profile["cash_over_threshold"]
    assert kb.get_profile()["active_vehicle"] == "Cavalcade"
    assert not kb.update_profile(id_flags={"vehicle": False})["id_flags"]["vehicle"]
    assert not kb.update_profile(unbanked_cash=0)["cash_over_threshold"]


def test_trunk_stash_round_trip(kb):
    kb.update_trunk("Cavalcade", ["rifle", "body armor"])
    assert kb.get_trunk("cavalcade")[0]["items"] == ["rifle", "body armor"]
    kb.update_trunk("Cavalcade", ["rifle"])
    assert kb.get_trunk("Cavalcade")[0]["items"] == ["rifle"]
    assert kb.delete_trunk("Cavalcade") and kb.get_trunk("Cavalcade") == []


def test_clip_metadata_and_alert_log(kb):
    clip = kb.add_clip(filename="a.mp4", thumb="a.jpg", duration=60.0, zone="Ocean Beach", region="Vice City",
                       reason="mission_passed", label="", transcript="nice")
    assert kb.list_clips()[0]["id"] == clip["id"]
    assert kb.rename_clip(clip["id"], "bridge jump")["label"] == "bridge jump"
    assert kb.delete_clip(clip["id"])["filename"] == "a.mp4" and kb.list_clips() == []
    kb.log_alert("wanted", "priority", "Heat on you.", zone="Ocean Beach")
    assert kb.recent_alerts()[0]["text"] == "Heat on you."


def test_import_json_marker_dump_with_lookup_tables(kb):
    dump = {
        "categories": [{"id": 7, "title": "Collectible Cards"}],
        "regions": [{"id": 1, "title": "Vice City"}],
        "locations": [
            {"id": 501, "title": "Card - pier", "category_id": 7, "region_id": 1, "latitude": 6900, "longitude": 7800,
             "description": "<p>Under the <b>pier</b>.</p>"},
            {"title": "", "category_id": 7},
        ],
    }
    report = importer.import_json(kb, json.dumps(dump), "mapdump").as_dict()
    assert report["items"] == 1 and report["skipped"] == 1
    item = next(i for i in kb.list_items(q="pier")["items"] if i["source"] == "mapdump")
    assert item["category"] == "collectible_card" and item["region"] == "Vice City"
    assert "<" not in item["notes"]
    assert kb.search("pier")


def test_import_csv_and_bounds_rescale(kb):
    # Latitude grows north while the app grid's y grows south, so lat 25 of 100 lands at y 7500.
    text = "name,type,zone,lng,lat\nStunt - canal gap,stunt jump,Little Cuba,50,25\n"
    report = importer.import_csv(kb, text, "sheet", bounds=(0, 0, 100, 100)).as_dict()
    assert report["items"] == 1
    item = next(i for i in kb.list_items()["items"] if i["source"] == "sheet")
    assert item["category"] == "stunt_jump"
    assert abs(item["x"] - 5000) < 1 and abs(item["y"] - 7500) < 1


def test_import_keeps_coordinates_already_on_the_app_grid(kb):
    rows = [{"name": "Card - grid", "category": "card", "x": 7800, "y": 6900}]
    report = importer.import_json(kb, json.dumps(rows), "grid").as_dict()
    item = next(i for i in kb.list_items()["items"] if i["source"] == "grid")
    assert (item["x"], item["y"]) == (7800, 6900) and not report["warnings"]


def test_import_markdown_folder(kb, tmp_path):
    wiki = tmp_path / "wiki"
    (wiki / "missions").mkdir(parents=True)
    (wiki / "missions" / "dock-job.md").write_text(
        "---\nmission: Dock Job\nweapons: SMG, pistol\ncompanion: Lucia\n---\n# Dock Job\nBring armor.\n"
    )
    (wiki / "tips.md").write_text("# ATM tips\nBank cash at any ATM before a risky job.\n")
    (wiki / "ignore.png").write_bytes(b"x")
    report = importer.import_path(kb, wiki).as_dict()
    assert report["missions"] == 1 and report["docs"] == 1
    assert kb.mission_briefing("dock job")["recommended_weapons"]
    assert kb.search("risky job")


def test_reimport_updates_instead_of_duplicating(kb):
    rows = [{"id": "x1", "name": "Card - roof", "category": "card", "zone": "Ocean Beach", "x": 1, "y": 2}]
    importer.import_json(kb, json.dumps(rows), "dump")
    before = kb.list_items()["total"]
    rows[0]["notes"] = "On the AC unit."
    importer.import_json(kb, json.dumps(rows), "dump")
    assert kb.list_items()["total"] == before
    assert any(i["notes"] == "On the AC unit." for i in kb.list_items(limit=500)["items"])
