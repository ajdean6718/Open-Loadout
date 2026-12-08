"""Bulk importer for community data.

Accepts:
- JSON marker dumps: a MapGenie-style object ({"locations": [...], "categories":
  [...], "regions": [...]}), GeoJSON FeatureCollections, a plain list of
  markers, or an object of lists grouped by category.
- CSV files with a header row.
- Markdown files or folders of them (wiki pages, tips, mission prep notes).

Field names are matched loosely, so most exports work without editing.
Re-importing the same file updates entries in place and never clears a
`found` checkmark.
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .db import KnowledgeBase, normalize_category

# Short front matter names people actually type in wiki notes.
_META_SHORT = {
    "recommended_weapons": ("weapons", "loadout"),
    "recommended_companion": ("companion", "partner"),
    "vehicle_advice": ("vehicle", "vehicles"),
    "missable_warnings": ("missable", "warnings"),
    "prep_notes": ("prep", "notes"),
}

WORLD = 10000.0  # the app's coordinate grid: 0..10000 on both axes

_ALIASES = {
    "id": ("id", "uid", "marker_id", "location_id", "slug", "key"),
    "name": ("name", "title", "label", "item", "marker"),
    "category": ("category", "type", "group", "kind", "category_name", "category_title", "layer"),
    "category_id": ("category_id", "categoryid", "cat_id", "type_id"),
    "region": ("region", "area", "region_name", "county", "map_region"),
    "region_id": ("region_id", "regionid"),
    "zone": ("zone", "district", "neighborhood", "neighbourhood", "location", "place", "subregion"),
    "x": ("x", "lng", "lon", "long", "longitude", "pos_x", "posx", "map_x"),
    "y": ("y", "lat", "latitude", "pos_y", "posy", "map_y"),
    "notes": ("notes", "description", "desc", "info", "details", "hint", "text"),
    "found": ("found", "checked", "collected", "done", "completed"),
}
_MISSION_KEYS = (
    "recommended_weapons",
    "recommended_companion",
    "vehicle_advice",
    "missable_warnings",
    "prep_notes",
)


@dataclass
class ImportReport:
    source: str
    items: int = 0
    missions: int = 0
    docs: int = 0
    zones: int = 0
    skipped: int = 0
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "items": self.items,
            "missions": self.missions,
            "docs": self.docs,
            "zones": self.zones,
            "skipped": self.skipped,
            "warnings": self.warnings[:20],
        }

    def merge(self, other: "ImportReport") -> None:
        self.items += other.items
        self.missions += other.missions
        self.docs += other.docs
        self.zones += other.zones
        self.skipped += other.skipped
        self.warnings.extend(other.warnings)


def _pick(row: dict[str, Any], field_name: str) -> Any:
    lowered = {str(k).strip().lower().replace(" ", "_"): v for k, v in row.items()}
    for alias in _ALIASES[field_name]:
        if alias in lowered and lowered[alias] not in (None, ""):
            return lowered[alias]
    return None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _strip_html(text: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(text or ""))
    text = re.sub(r"\*\*|__", "", text)
    return re.sub(r"\s+", " ", text).strip()


# ------------------------------------------------------------------ flatten
def _flatten_json(data: Any) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, str]]:
    """Return (marker rows, category id -> name, region id -> name)."""
    categories: dict[str, str] = {}
    regions: dict[str, str] = {}
    rows: list[dict[str, Any]] = []

    def take_lookup(value: Any, target: dict[str, str]) -> None:
        entries = value.values() if isinstance(value, dict) else value
        for entry in entries or []:
            if isinstance(entry, dict) and "id" in entry:
                target[str(entry["id"])] = str(entry.get("title") or entry.get("name") or entry["id"])

    if isinstance(data, dict) and data.get("type") == "FeatureCollection":
        for feature in data.get("features", []):
            props = dict(feature.get("properties") or {})
            coords = (feature.get("geometry") or {}).get("coordinates") or []
            if len(coords) >= 2:
                props.setdefault("x", coords[0])
                props.setdefault("y", coords[1])
            if "id" in feature:
                props.setdefault("id", feature["id"])
            rows.append(props)
        return rows, categories, regions

    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)], categories, regions

    if isinstance(data, dict):
        take_lookup(data.get("categories"), categories)
        take_lookup(data.get("regions"), regions)
        # MapGenie nests categories inside groups.
        for group in data.get("groups") or []:
            if isinstance(group, dict):
                take_lookup(group.get("categories"), categories)
        for key in ("locations", "markers", "items", "points", "data", "results"):
            value = data.get(key)
            if isinstance(value, list):
                rows.extend(r for r in value if isinstance(r, dict))
        if not rows:
            # Object of lists keyed by category name.
            for key, value in data.items():
                if isinstance(value, list) and value and isinstance(value[0], dict):
                    for entry in value:
                        entry = dict(entry)
                        entry.setdefault("category", key)
                        rows.append(entry)
    return rows, categories, regions


def _transform(rows: list[dict[str, Any]], bounds: tuple[float, float, float, float] | None, report: ImportReport) -> None:
    """Scale coordinates onto the app's 0..10000 grid when they are not already on it."""
    points = [(r["x"], r["y"]) for r in rows if r.get("x") is not None and r.get("y") is not None]
    if not points:
        return
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    if bounds is None:
        if min(xs) >= 0 and min(ys) >= 0 and max(xs) <= WORLD and max(ys) <= WORLD and max(xs + ys) > 180:
            return  # already looks like grid coordinates
        bounds = (min(xs), min(ys), max(xs), max(ys))
        report.warnings.append(
            "Coordinates were scaled to the app grid using this file's own extents. "
            "Pass --bounds minx,miny,maxx,maxy for an exact fit to your map image."
        )
    min_x, min_y, max_x, max_y = bounds
    span_x = (max_x - min_x) or 1.0
    span_y = (max_y - min_y) or 1.0
    latlng = max(abs(v) for v in xs + ys) <= 180
    for r in rows:
        if r.get("x") is None or r.get("y") is None:
            continue
        r["x"] = round((r["x"] - min_x) / span_x * WORLD, 1)
        ny = (r["y"] - min_y) / span_y
        # Latitude grows north, the grid's y grows south.
        r["y"] = round((1 - ny if latlng else ny) * WORLD, 1)


# ------------------------------------------------------------------- import
def import_rows(
    kb: KnowledgeBase,
    raw_rows: Iterable[dict[str, Any]],
    source: str,
    categories: dict[str, str] | None = None,
    regions: dict[str, str] | None = None,
    bounds: tuple[float, float, float, float] | None = None,
    default_category: str | None = None,
    default_region: str | None = None,
) -> ImportReport:
    report = ImportReport(source=source)
    categories, regions = categories or {}, regions or {}
    known_regions = {r["name"].lower(): r["name"] for r in kb.regions()}
    prepared: list[dict[str, Any]] = []
    for raw in raw_rows:
        if any(k in {str(c).lower() for c in raw} for k in ("mission_name", "mission")):
            name = raw.get("mission_name") or raw.get("mission")
            if name:
                kb.upsert_mission({"mission_name": name, **{k: raw.get(k) for k in _MISSION_KEYS}, "source": source}, commit=False)
                report.missions += 1
                continue
        name = _pick(raw, "name")
        if not name:
            report.skipped += 1
            continue
        category = _pick(raw, "category")
        if category is None:
            cat_id = _pick(raw, "category_id")
            category = categories.get(str(cat_id)) if cat_id is not None else None
        region = _pick(raw, "region")
        if region is None:
            region_id = _pick(raw, "region_id")
            region = regions.get(str(region_id)) if region_id is not None else None
        region = str(region or default_region or "").strip()
        region = known_regions.get(region.lower(), region)
        zone = str(_pick(raw, "zone") or "").strip()
        try:
            x = float(_pick(raw, "x")) if _pick(raw, "x") is not None else None
            y = float(_pick(raw, "y")) if _pick(raw, "y") is not None else None
        except (TypeError, ValueError):
            x = y = None
        raw_id = _pick(raw, "id")
        cat = normalize_category(category or default_category or "other")
        prepared.append(
            {
                "id": f"{_slug(source)}-{raw_id}" if raw_id is not None else f"{_slug(source)}-{cat}-{_slug(str(name))}",
                "name": _strip_html(name),
                "category": cat,
                "region": region,
                "zone": zone,
                "x": x,
                "y": y,
                "notes": _strip_html(_pick(raw, "notes")),
                "source": source,
                "verified": 1,
                "_found": _pick(raw, "found"),
            }
        )
    _transform(prepared, bounds, report)
    seen_zones: set[tuple[str, str]] = set()
    for item in prepared:
        found = item.pop("_found")
        kb.upsert_item(item, commit=False)
        report.items += 1
        if str(found).strip().lower() in {"1", "true", "yes", "x"}:
            kb.set_found(item["id"], True)
        if item["zone"] and item["region"] and (item["zone"], item["region"]) not in seen_zones:
            seen_zones.add((item["zone"], item["region"]))
    existing = {z["name"].lower() for z in kb.zones()}
    for zone, region in seen_zones:
        if zone.lower() not in existing:
            kb.upsert_zone(zone, region)
            report.zones += 1
    kb.conn.commit()
    return report


def import_json(kb: KnowledgeBase, text: str, source: str, **kwargs: Any) -> ImportReport:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        report = ImportReport(source=source)
        report.warnings.append(f"Not valid JSON: {exc}")
        return report
    rows, categories, regions = _flatten_json(data)
    report = import_rows(kb, rows, source, categories, regions, **kwargs)
    if not rows:
        report.warnings.append("No marker list found in this JSON file.")
    return report


def import_csv(kb: KnowledgeBase, text: str, source: str, **kwargs: Any) -> ImportReport:
    sample = text[:2048]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.DictReader(io.StringIO(text), dialect=dialect))
    return import_rows(kb, rows, source, **kwargs)


def _front_matter(text: str) -> tuple[dict[str, str], str]:
    meta: dict[str, str] = {}
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[3:end].splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    meta[key.strip().lower()] = value.strip().strip("\"'")
            text = text[end + 4 :]
    return meta, text.strip()


def import_markdown(kb: KnowledgeBase, text: str, source: str, filename: str = "", folder: str = "") -> ImportReport:
    """One Markdown file becomes a doc, or a mission brief when it carries mission fields."""
    report = ImportReport(source=source)
    meta, body = _front_matter(text)
    heading = re.search(r"^#\s+(.+)$", body, flags=re.MULTILINE)
    title = meta.get("title") or (heading.group(1).strip() if heading else Path(filename).stem.replace("-", " ").replace("_", " ").title())
    if not title or not body:
        report.skipped += 1
        return report
    category = (meta.get("category") or folder or "wiki").strip().lower()
    is_mission = category in {"mission", "missions"} or "mission_name" in meta or "mission" in meta or any(k in meta for k in _MISSION_KEYS)
    if is_mission:
        fields = {k: meta.get(k) or next((meta[a] for a in _META_SHORT[k] if meta.get(a)), "") for k in _MISSION_KEYS}
        # Sections like "## Weapons" fill fields the front matter left empty.
        sections = {
            m.group(1).strip().lower(): m.group(2).strip()
            for m in re.finditer(r"^##\s+(.+?)\n(.*?)(?=^##\s|\Z)", body, flags=re.MULTILINE | re.DOTALL)
        }
        for key, words in (
            ("recommended_weapons", ("weapon", "loadout")),
            ("recommended_companion", ("companion", "partner", "crew")),
            ("vehicle_advice", ("vehicle", "car")),
            ("missable_warnings", ("missable", "warning")),
            ("prep_notes", ("prep", "notes", "tips")),
        ):
            if not fields[key]:
                for name, content in sections.items():
                    if any(w in name for w in words):
                        fields[key] = re.sub(r"\s+", " ", content)
                        break
        if not fields["prep_notes"] and not sections:
            fields["prep_notes"] = re.sub(r"\s+", " ", re.sub(r"^#.+$", "", body, flags=re.MULTILINE)).strip()
        kb.upsert_mission({"mission_name": meta.get("mission_name") or meta.get("mission") or title, **fields, "source": source})
        report.missions += 1
    else:
        kb.upsert_doc(title, body, category, source=source)
        report.docs += 1
    return report


def import_path(kb: KnowledgeBase, path: Path, source: str | None = None, **kwargs: Any) -> ImportReport:
    """Import a file or a folder (recursively)."""
    path = Path(path)
    total = ImportReport(source=source or path.name)
    files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
    for file in files:
        suffix = file.suffix.lower()
        if suffix not in {".json", ".geojson", ".csv", ".tsv", ".md", ".markdown"}:
            continue
        label = source or file.stem
        folder = file.parent.name if path.is_dir() and file.parent != path else ""
        total.merge(import_text(kb, file.read_text(encoding="utf-8", errors="replace"), file.name, label, folder=folder, **kwargs))
    if not files:
        total.warnings.append(f"Nothing to import at {path}")
    return total


def import_text(kb: KnowledgeBase, text: str, filename: str, source: str | None = None, folder: str = "", **kwargs: Any) -> ImportReport:
    suffix = Path(filename).suffix.lower()
    label = source or Path(filename).stem
    if suffix in {".json", ".geojson"}:
        return import_json(kb, text, label, **kwargs)
    if suffix in {".csv", ".tsv"}:
        return import_csv(kb, text, label, **kwargs)
    if suffix in {".md", ".markdown"}:
        return import_markdown(kb, text, label, filename=filename, folder=folder)
    report = ImportReport(source=label)
    report.skipped += 1
    report.warnings.append(f"Unsupported file type: {filename}")
    return report
