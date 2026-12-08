"""SQLite access for the Leonida knowledge base.

One connection per thread (SQLite is happiest that way), WAL mode so the vision
loop, the API and the voice agent can all read while one of them writes.
"""

from __future__ import annotations

import difflib
import json
import math
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA = (Path(__file__).parent / "schema.sql").read_text()

CATEGORIES: dict[str, str] = {
    "collectible_card": "Collectible cards",
    "stunt_jump": "Stunt jumps",
    "wildlife": "Wildlife studies",
    "hidden_package": "Hidden packages",
    "fence": "Fences",
    "shop": "Shops",
    "gym": "Gyms",
    "atm": "ATMs and banks",
    "landmark": "Landmarks",
    "activity": "Activities",
    "other": "Other",
}
# Categories that count toward 100 percent completion.
TRACKED = ("collectible_card", "stunt_jump", "wildlife", "hidden_package")
DEFAULT_FLAGS = {"face": False, "outfit": False, "weapon": False, "vehicle": False}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rows(cursor: sqlite3.Cursor) -> list[dict[str, Any]]:
    return [dict(r) for r in cursor.fetchall()]


class KnowledgeBase:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._local = threading.local()
        self._write_lock = threading.RLock()
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._write_lock:
            self.conn.executescript(SCHEMA)
            self.conn.execute("INSERT OR IGNORE INTO profile (id, updated_at) VALUES (1, ?)", (now_iso(),))
            self.conn.commit()

    # ------------------------------------------------------------ connection
    @property
    def conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=15, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn = conn
        return conn

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    def is_empty(self) -> bool:
        return self.conn.execute("SELECT COUNT(*) FROM regions").fetchone()[0] == 0

    # ------------------------------------------------------------------- FTS
    def _index(self, ref_type: str, ref_id: Any, title: str, body: str, category: str) -> None:
        self.conn.execute("DELETE FROM kb_fts WHERE ref_type = ? AND ref_id = ?", (ref_type, str(ref_id)))
        self.conn.execute(
            "INSERT INTO kb_fts (title, body, category, ref_type, ref_id) VALUES (?, ?, ?, ?, ?)",
            (title, body, category, ref_type, str(ref_id)),
        )

    def rebuild_index(self) -> int:
        with self._write_lock:
            c = self.conn
            c.execute("DELETE FROM kb_fts")
            for r in c.execute("SELECT * FROM items").fetchall():
                self._index("item", r["id"], r["name"], _item_body(r), r["category"])
            for r in c.execute("SELECT * FROM missions").fetchall():
                self._index("mission", r["id"], r["mission_name"], _mission_body(r), "mission")
            for r in c.execute("SELECT * FROM kb_docs").fetchall():
                self._index("doc", r["id"], r["title"], r["body"], r["category"])
            for r in c.execute("SELECT * FROM zones").fetchall():
                self._index("zone", r["id"], r["name"], f"{r['region']} zone {r['aliases']}", "zone")
            c.commit()
            return c.execute("SELECT COUNT(*) FROM kb_fts").fetchone()[0]

    def search(self, query: str, category: str | None = None, limit: int = 12) -> list[dict[str, Any]]:
        """Full-text search across items, missions, zones and docs."""
        words = re.findall(r"[\w']+", query.lower())
        if not words:
            return []
        attempts = [
            " ".join(f'"{w}"' for w in words[:-1]) + f' "{words[-1]}"*',   # all words, last as prefix
            " OR ".join(f'"{w}"*' for w in words),                          # any word
        ]
        sql = (
            "SELECT ref_type, ref_id, category, title, "
            "snippet(kb_fts, 1, '', '', ' ... ', 28) AS snippet, bm25(kb_fts, 4.0, 1.0) AS score "
            "FROM kb_fts WHERE kb_fts MATCH ? {cat} ORDER BY score LIMIT ?"
        )
        for match in attempts:
            params: list[Any] = [match.strip()]
            cat = ""
            if category:
                cat = "AND category = ?"
                params.append(normalize_category(category) if category not in ("mission", "zone") else category)
            params.append(limit)
            try:
                rows = _rows(self.conn.execute(sql.format(cat=cat), params))
            except sqlite3.OperationalError:
                rows = []
            if rows:
                return rows
        return []

    # ---------------------------------------------------------------- regions
    def regions(self) -> list[dict[str, Any]]:
        return _rows(self.conn.execute("SELECT * FROM regions ORDER BY id"))

    def upsert_region(self, slug: str, name: str, blurb: str = "") -> None:
        with self._write_lock:
            self.conn.execute(
                "INSERT INTO regions (slug, name, blurb) VALUES (?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET blurb = excluded.blurb",
                (slug, name, blurb),
            )
            self.conn.commit()

    def zones(self, region: str | None = None) -> list[dict[str, Any]]:
        if region:
            return _rows(self.conn.execute("SELECT * FROM zones WHERE region = ? ORDER BY name", (region,)))
        return _rows(self.conn.execute("SELECT * FROM zones ORDER BY region, name"))

    def upsert_zone(self, name: str, region: str, aliases: str = "", x: float | None = None, y: float | None = None) -> None:
        with self._write_lock:
            self.conn.execute(
                "INSERT INTO zones (name, region, aliases, x, y) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET region = excluded.region, "
                "aliases = CASE WHEN excluded.aliases != '' THEN excluded.aliases ELSE zones.aliases END, "
                "x = COALESCE(excluded.x, zones.x), y = COALESCE(excluded.y, zones.y)",
                (name, region, aliases, x, y),
            )
            self.conn.commit()

    def zone_names(self) -> dict[str, dict[str, Any]]:
        """Every name the OCR might read, mapped to its zone row."""
        out: dict[str, dict[str, Any]] = {}
        for z in self.zones():
            out[z["name"].upper()] = z
            for alias in filter(None, (a.strip() for a in z["aliases"].split(","))):
                out[alias.upper()] = z
        for r in self.regions():
            out.setdefault(r["name"].upper(), {"name": r["name"], "region": r["name"], "x": None, "y": None})
        return out

    def region_for_zone(self, zone: str) -> str:
        row = self.conn.execute("SELECT region FROM zones WHERE name = ?", (zone,)).fetchone()
        if row:
            return row["region"]
        row = self.conn.execute("SELECT name FROM regions WHERE name = ? COLLATE NOCASE", (zone,)).fetchone()
        return row["name"] if row else ""

    # ------------------------------------------------------------------ items
    def upsert_item(self, item: dict[str, Any], commit: bool = True) -> str:
        """Insert or update an item. An existing `found` mark is never cleared."""
        item_id = str(item["id"])
        category = normalize_category(item.get("category", "other"))
        with self._write_lock:
            self.conn.execute(
                "INSERT INTO items (id, name, category, region, zone, x, y, notes, source, verified) "
                "VALUES (:id, :name, :category, :region, :zone, :x, :y, :notes, :source, :verified) "
                "ON CONFLICT(id) DO UPDATE SET name = excluded.name, category = excluded.category, "
                "region = excluded.region, zone = excluded.zone, x = excluded.x, y = excluded.y, "
                "notes = excluded.notes, source = excluded.source, verified = excluded.verified",
                {
                    "id": item_id,
                    "name": str(item.get("name") or item_id).strip(),
                    "category": category,
                    "region": str(item.get("region") or "").strip(),
                    "zone": str(item.get("zone") or "").strip(),
                    "x": _num(item.get("x")),
                    "y": _num(item.get("y")),
                    "notes": str(item.get("notes") or "").strip(),
                    "source": str(item.get("source") or "manual"),
                    "verified": int(bool(item.get("verified", 0))),
                },
            )
            row = self.conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
            self._index("item", item_id, row["name"], _item_body(row), row["category"])
            if commit:
                self.conn.commit()
        return item_id

    def get_item(self, item_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return dict(row) if row else None

    def list_items(
        self,
        region: str | None = None,
        category: str | None = None,
        zone: str | None = None,
        found: bool | None = None,
        q: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> dict[str, Any]:
        where, params = ["1=1"], []
        if region:
            where.append("region = ?")
            params.append(region)
        if category:
            where.append("category = ?")
            params.append(normalize_category(category))
        if zone:
            where.append("zone = ?")
            params.append(zone)
        if found is not None:
            where.append("found = ?")
            params.append(int(found))
        if q:
            ids = [r["ref_id"] for r in self.search(q, limit=400) if r["ref_type"] == "item"]
            if not ids:
                return {"total": 0, "items": []}
            where.append(f"id IN ({','.join('?' * len(ids))})")
            params.extend(ids)
        clause = " AND ".join(where)
        total = self.conn.execute(f"SELECT COUNT(*) FROM items WHERE {clause}", params).fetchone()[0]
        rows = _rows(
            self.conn.execute(
                f"SELECT * FROM items WHERE {clause} ORDER BY found, region, zone, category, name LIMIT ? OFFSET ?",
                [*params, limit, offset],
            )
        )
        return {"total": total, "items": rows}

    def set_found(self, item_id: str, found: bool = True) -> dict[str, Any] | None:
        with self._write_lock:
            cur = self.conn.execute(
                "UPDATE items SET found = ?, found_at = ? WHERE id = ?",
                (int(found), now_iso() if found else None, item_id),
            )
            self.conn.commit()
            if cur.rowcount == 0:
                return None
        return self.get_item(item_id)

    def nearby(
        self,
        zone: str | None = None,
        x: float | None = None,
        y: float | None = None,
        radius: float = 350,
        categories: Iterable[str] | None = None,
        include_found: bool = False,
        limit: int = 25,
    ) -> list[dict[str, Any]]:
        """Unchecked items near a coordinate (preferred) or inside a zone."""
        where, params = [], []
        if not include_found:
            where.append("found = 0")
        cats = [normalize_category(c) for c in categories] if categories else None
        if cats:
            where.append(f"category IN ({','.join('?' * len(cats))})")
            params.extend(cats)
        results: list[dict[str, Any]] = []
        if x is not None and y is not None:
            w = [*where, "x BETWEEN ? AND ?", "y BETWEEN ? AND ?"]
            p = [*params, x - radius, x + radius, y - radius, y + radius]
            for row in _rows(self.conn.execute(f"SELECT * FROM items WHERE {' AND '.join(w)}", p)):
                dist = math.hypot(row["x"] - x, row["y"] - y)
                if dist <= radius:
                    row["distance"] = round(dist, 1)
                    results.append(row)
            results.sort(key=lambda r: r["distance"])
        if not results and zone:
            w = [*where, "(zone = ? OR (zone = '' AND region = ?))"]
            p = [*params, zone, zone]
            results = _rows(
                self.conn.execute(f"SELECT * FROM items WHERE {' AND '.join(w)} ORDER BY category, name", p)
            )
            if x is not None and y is not None:
                for row in results:
                    if row["x"] is not None and row["y"] is not None:
                        row["distance"] = round(math.hypot(row["x"] - x, row["y"] - y), 1)
        return results[:limit]

    def match_item_by_name(self, text: str, zone: str | None = None, cutoff: float = 0.72) -> dict[str, Any] | None:
        """Best unfound item whose name appears in a line of on-screen text."""
        target = _squash(text)
        if len(target) < 4:
            return None
        sql, params = "SELECT * FROM items WHERE found = 0", []
        if zone:
            sql += " AND zone = ?"
            params.append(zone)
        best, best_score = None, cutoff
        for row in self.conn.execute(sql, params).fetchall():
            name = _squash(row["name"])
            if not name:
                continue
            score = 1.0 if name in target else difflib.SequenceMatcher(None, name, target).ratio()
            if score > best_score:
                best, best_score = dict(row), score
        return best

    def stats(self) -> dict[str, Any]:
        by_region = _rows(
            self.conn.execute(
                f"SELECT region, category, COUNT(*) AS total, SUM(found) AS found FROM items "
                f"WHERE category IN ({','.join('?' * len(TRACKED))}) GROUP BY region, category",
                TRACKED,
            )
        )
        total = sum(r["total"] for r in by_region)
        found = sum(r["found"] or 0 for r in by_region)
        counts = {
            r["k"]: r["n"]
            for r in self.conn.execute(
                "SELECT 'items' AS k, COUNT(*) AS n FROM items UNION ALL "
                "SELECT 'missions', COUNT(*) FROM missions UNION ALL "
                "SELECT 'docs', COUNT(*) FROM kb_docs UNION ALL "
                "SELECT 'zones', COUNT(*) FROM zones UNION ALL "
                "SELECT 'sample_items', COUNT(*) FROM items WHERE verified = 0 AND source = 'starter'"
            ).fetchall()
        }
        return {
            "total": total,
            "found": found,
            "percent": round(100 * found / total, 1) if total else 0.0,
            "by_region": by_region,
            "counts": counts,
            "categories": CATEGORIES,
            "tracked": list(TRACKED),
        }

    # --------------------------------------------------------------- missions
    def upsert_mission(self, m: dict[str, Any], commit: bool = True) -> None:
        with self._write_lock:
            self.conn.execute(
                "INSERT INTO missions (mission_name, recommended_weapons, recommended_companion, vehicle_advice, "
                "missable_warnings, prep_notes, source) VALUES (:mission_name, :recommended_weapons, "
                ":recommended_companion, :vehicle_advice, :missable_warnings, :prep_notes, :source) "
                "ON CONFLICT(mission_name) DO UPDATE SET recommended_weapons = excluded.recommended_weapons, "
                "recommended_companion = excluded.recommended_companion, vehicle_advice = excluded.vehicle_advice, "
                "missable_warnings = excluded.missable_warnings, prep_notes = excluded.prep_notes, source = excluded.source",
                {
                    "mission_name": str(m["mission_name"]).strip(),
                    "recommended_weapons": _text(m.get("recommended_weapons")),
                    "recommended_companion": _text(m.get("recommended_companion")),
                    "vehicle_advice": _text(m.get("vehicle_advice")),
                    "missable_warnings": _text(m.get("missable_warnings")),
                    "prep_notes": _text(m.get("prep_notes")),
                    "source": str(m.get("source") or "manual"),
                },
            )
            row = self.conn.execute("SELECT * FROM missions WHERE mission_name = ?", (str(m["mission_name"]).strip(),)).fetchone()
            self._index("mission", row["id"], row["mission_name"], _mission_body(row), "mission")
            if commit:
                self.conn.commit()

    def missions(self) -> list[dict[str, Any]]:
        return _rows(self.conn.execute("SELECT * FROM missions ORDER BY mission_name"))

    def mission_briefing(self, mission_name: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM missions WHERE mission_name = ?", (mission_name.strip(),)).fetchone()
        if row:
            return dict(row)
        names = [r["mission_name"] for r in self.conn.execute("SELECT mission_name FROM missions").fetchall()]
        lowered = {n.lower(): n for n in names}
        wanted = mission_name.strip().lower()
        for low, original in lowered.items():
            if wanted and (wanted in low or low in wanted):
                return dict(self.conn.execute("SELECT * FROM missions WHERE mission_name = ?", (original,)).fetchone())
        close = difflib.get_close_matches(wanted, list(lowered), n=1, cutoff=0.6)
        if close:
            return dict(self.conn.execute("SELECT * FROM missions WHERE mission_name = ?", (lowered[close[0]],)).fetchone())
        # Last resort: full text search, but only when the title shares a real word with
        # the request. A wrong briefing is worse than "nothing on file".
        asked = set(re.findall(r"[a-z0-9]{4,}", wanted)) - {"mission", "missions"}
        for hit in self.search(mission_name, category="mission", limit=3):
            found = self.conn.execute("SELECT * FROM missions WHERE id = ?", (hit["ref_id"],)).fetchone()
            if found and asked & set(re.findall(r"[a-z0-9]{4,}", found["mission_name"].lower())):
                return dict(found)
        return None

    # ------------------------------------------------------------------- docs
    def upsert_doc(self, title: str, body: str, category: str = "tip", source: str = "manual", commit: bool = True) -> None:
        with self._write_lock:
            self.conn.execute(
                "INSERT INTO kb_docs (title, category, body, source) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(title, category) DO UPDATE SET body = excluded.body, source = excluded.source",
                (title.strip(), category.strip().lower() or "tip", body.strip(), source),
            )
            row = self.conn.execute(
                "SELECT * FROM kb_docs WHERE title = ? AND category = ?", (title.strip(), category.strip().lower() or "tip")
            ).fetchone()
            self._index("doc", row["id"], row["title"], row["body"], row["category"])
            if commit:
                self.conn.commit()

    def get_doc(self, doc_id: int) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM kb_docs WHERE id = ?", (doc_id,)).fetchone()
        return dict(row) if row else None

    def resolve_hit(self, hit: dict[str, Any]) -> dict[str, Any]:
        """Expand a search hit into the full record."""
        kind, ref = hit["ref_type"], hit["ref_id"]
        record: dict[str, Any] | None = None
        if kind == "item":
            record = self.get_item(ref)
        elif kind == "doc":
            record = self.get_doc(int(ref))
        elif kind == "mission":
            row = self.conn.execute("SELECT * FROM missions WHERE id = ?", (int(ref),)).fetchone()
            record = dict(row) if row else None
        elif kind == "zone":
            row = self.conn.execute("SELECT * FROM zones WHERE id = ?", (int(ref),)).fetchone()
            record = dict(row) if row else None
        return {**hit, "record": record}

    # ---------------------------------------------------------------- profile
    def get_profile(self) -> dict[str, Any]:
        row = dict(self.conn.execute("SELECT * FROM profile WHERE id = 1").fetchone())
        try:
            flags = {**DEFAULT_FLAGS, **json.loads(row.pop("id_flags_json") or "{}")}
        except json.JSONDecodeError:
            flags = dict(DEFAULT_FLAGS)
        row["id_flags"] = flags
        row["cash_over_threshold"] = row["unbanked_cash"] >= row["cash_warning_threshold"] > 0
        row.pop("id", None)
        return row

    def update_profile(
        self,
        unbanked_cash: int | None = None,
        cash_warning_threshold: int | None = None,
        id_flags: dict[str, bool] | None = None,
        wanted_level: int | None = None,
        active_vehicle: str | None = None,
    ) -> dict[str, Any]:
        current = self.get_profile()
        flags = dict(current["id_flags"])
        if id_flags:
            for key, value in id_flags.items():
                if key in DEFAULT_FLAGS and value is not None:
                    flags[key] = bool(value)
        with self._write_lock:
            self.conn.execute(
                "UPDATE profile SET unbanked_cash = ?, cash_warning_threshold = ?, id_flags_json = ?, "
                "wanted_level = ?, active_vehicle = ?, updated_at = ? WHERE id = 1",
                (
                    max(0, int(unbanked_cash)) if unbanked_cash is not None else current["unbanked_cash"],
                    max(0, int(cash_warning_threshold)) if cash_warning_threshold is not None else current["cash_warning_threshold"],
                    json.dumps(flags),
                    min(6, max(0, int(wanted_level))) if wanted_level is not None else current["wanted_level"],
                    active_vehicle.strip() if active_vehicle is not None else current["active_vehicle"],
                    now_iso(),
                ),
            )
            self.conn.commit()
        return self.get_profile()

    # ------------------------------------------------------------------ trunk
    def get_trunk(self, vehicle_name: str | None = None) -> list[dict[str, Any]]:
        if vehicle_name:
            rows = self.conn.execute("SELECT * FROM trunk_stashes WHERE vehicle_name = ?", (vehicle_name.strip(),)).fetchall()
            if not rows:
                names = [r["vehicle_name"] for r in self.conn.execute("SELECT vehicle_name FROM trunk_stashes").fetchall()]
                close = difflib.get_close_matches(vehicle_name.strip().lower(), [n.lower() for n in names], n=1, cutoff=0.6)
                if close:
                    rows = self.conn.execute("SELECT * FROM trunk_stashes WHERE lower(vehicle_name) = ?", (close[0],)).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM trunk_stashes ORDER BY vehicle_name").fetchall()
        return [
            {"vehicle_name": r["vehicle_name"], "items": json.loads(r["items_json"] or "[]"), "updated_at": r["updated_at"]}
            for r in rows
        ]

    def update_trunk(self, vehicle_name: str, items: list[str]) -> dict[str, Any]:
        name = vehicle_name.strip()
        clean = [str(i).strip() for i in items if str(i).strip()]
        with self._write_lock:
            self.conn.execute(
                "INSERT INTO trunk_stashes (vehicle_name, items_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(vehicle_name) DO UPDATE SET items_json = excluded.items_json, updated_at = excluded.updated_at",
                (name, json.dumps(clean), now_iso()),
            )
            self.conn.commit()
        return self.get_trunk(name)[0]

    def delete_trunk(self, vehicle_name: str) -> bool:
        with self._write_lock:
            cur = self.conn.execute("DELETE FROM trunk_stashes WHERE vehicle_name = ?", (vehicle_name.strip(),))
            self.conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------ clips
    def add_clip(self, **clip: Any) -> dict[str, Any]:
        with self._write_lock:
            cur = self.conn.execute(
                "INSERT INTO clips (filename, thumb, created_at, duration, reason, label, region, zone, transcript) "
                "VALUES (:filename, :thumb, :created_at, :duration, :reason, :label, :region, :zone, :transcript)",
                {
                    "filename": clip["filename"],
                    "thumb": clip.get("thumb"),
                    "created_at": clip.get("created_at") or now_iso(),
                    "duration": float(clip.get("duration") or 0),
                    "reason": clip.get("reason") or "manual",
                    "label": clip.get("label") or "",
                    "region": clip.get("region") or "",
                    "zone": clip.get("zone") or "",
                    "transcript": clip.get("transcript") or "",
                },
            )
            self.conn.commit()
            return self.get_clip(cur.lastrowid)  # type: ignore[arg-type,return-value]

    def get_clip(self, clip_id: int) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
        return dict(row) if row else None

    def list_clips(self, limit: int = 200) -> list[dict[str, Any]]:
        return _rows(self.conn.execute("SELECT * FROM clips ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)))

    def rename_clip(self, clip_id: int, label: str) -> dict[str, Any] | None:
        with self._write_lock:
            self.conn.execute("UPDATE clips SET label = ? WHERE id = ?", (label.strip()[:120], clip_id))
            self.conn.commit()
        return self.get_clip(clip_id)

    def delete_clip(self, clip_id: int) -> dict[str, Any] | None:
        clip = self.get_clip(clip_id)
        if clip:
            with self._write_lock:
                self.conn.execute("DELETE FROM clips WHERE id = ?", (clip_id,))
                self.conn.commit()
        return clip

    # ----------------------------------------------------------------- alerts
    def log_alert(self, kind: str, priority: str, text: str, zone: str = "", item_id: str | None = None, status: str = "spoken") -> int:
        with self._write_lock:
            cur = self.conn.execute(
                "INSERT INTO alerts (created_at, kind, priority, text, zone, item_id, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (now_iso(), kind, priority, text, zone, item_id, status),
            )
            self.conn.commit()
            return int(cur.lastrowid or 0)

    def recent_alerts(self, limit: int = 30) -> list[dict[str, Any]]:
        return _rows(self.conn.execute("SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,)))


# -------------------------------------------------------------------- helpers
_CATEGORY_ALIASES = {
    "card": "collectible_card",
    "cards": "collectible_card",
    "collectible": "collectible_card",
    "collectibles": "collectible_card",
    "collectible card": "collectible_card",
    "collectible cards": "collectible_card",
    "trading card": "collectible_card",
    "trading cards": "collectible_card",
    "stunt": "stunt_jump",
    "stunt jump": "stunt_jump",
    "stunt jumps": "stunt_jump",
    "jump": "stunt_jump",
    "animal": "wildlife",
    "animals": "wildlife",
    "wildlife study": "wildlife",
    "wildlife studies": "wildlife",
    "animal study": "wildlife",
    "zoo": "wildlife",
    "package": "hidden_package",
    "packages": "hidden_package",
    "hidden package": "hidden_package",
    "hidden packages": "hidden_package",
    "fences": "fence",
    "pawn shop": "fence",
    "pawn": "fence",
    "store": "shop",
    "stores": "shop",
    "shops": "shop",
    "clothing": "shop",
    "ammu-nation": "shop",
    "ammunation": "shop",
    "gun store": "shop",
    "gyms": "gym",
    "atms": "atm",
    "bank": "atm",
    "banks": "atm",
    "landmarks": "landmark",
    "point of interest": "landmark",
    "poi": "landmark",
    "activities": "activity",
}


def normalize_category(value: Any) -> str:
    text = str(value or "").strip().lower().replace("_", " ").replace("-", " ")
    text = re.sub(r"\s+", " ", text)
    if not text:
        return "other"
    key = text.replace(" ", "_")
    if key in CATEGORIES:
        return key
    if text in _CATEGORY_ALIASES:
        return _CATEGORY_ALIASES[text]
    for alias, cat in _CATEGORY_ALIASES.items():
        if len(alias) > 4 and alias in text:
            return cat
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_") or "other"


def _item_body(row: Any) -> str:
    label = CATEGORIES.get(row["category"], row["category"].replace("_", " "))
    return f"{label}. {row['zone']} {row['region']}. {row['notes']}"


def _mission_body(row: Any) -> str:
    return " ".join(
        f"{label}: {row[key]}"
        for key, label in (
            ("recommended_weapons", "Weapons"),
            ("recommended_companion", "Companion"),
            ("vehicle_advice", "Vehicle"),
            ("missable_warnings", "Missable"),
            ("prep_notes", "Prep"),
        )
        if row[key]
    )


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return str(value).strip()


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())
