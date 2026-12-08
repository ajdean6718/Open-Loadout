-- OVERWATCH local knowledge base. SQLite + FTS5.

CREATE TABLE IF NOT EXISTS regions (
    id      INTEGER PRIMARY KEY,
    slug    TEXT NOT NULL UNIQUE,
    name    TEXT NOT NULL UNIQUE,
    blurb   TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS zones (
    id      INTEGER PRIMARY KEY,
    name    TEXT NOT NULL UNIQUE COLLATE NOCASE,
    region  TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '',     -- comma separated OCR-friendly variants
    x       REAL,
    y       REAL
);

-- Everything you can check off or visit: collectibles, stunt jumps, wildlife,
-- hidden packages, fences, shops, gyms, ATMs and so on.
CREATE TABLE IF NOT EXISTS items (
    id        TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    category  TEXT NOT NULL,
    region    TEXT NOT NULL DEFAULT '',
    zone      TEXT NOT NULL DEFAULT '' COLLATE NOCASE,
    x         REAL,
    y         REAL,
    notes     TEXT NOT NULL DEFAULT '',
    found     INTEGER NOT NULL DEFAULT 0,
    found_at  TEXT,
    source    TEXT NOT NULL DEFAULT 'manual',
    verified  INTEGER NOT NULL DEFAULT 0   -- 0 = starter sample or unchecked import
);
CREATE INDEX IF NOT EXISTS idx_items_zone ON items(zone);
CREATE INDEX IF NOT EXISTS idx_items_region ON items(region);
CREATE INDEX IF NOT EXISTS idx_items_category ON items(category);
CREATE INDEX IF NOT EXISTS idx_items_found ON items(found);

CREATE TABLE IF NOT EXISTS missions (
    id                     INTEGER PRIMARY KEY,
    mission_name           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    recommended_weapons    TEXT NOT NULL DEFAULT '',
    recommended_companion  TEXT NOT NULL DEFAULT '',
    vehicle_advice         TEXT NOT NULL DEFAULT '',
    missable_warnings      TEXT NOT NULL DEFAULT '',
    prep_notes             TEXT NOT NULL DEFAULT '',
    source                 TEXT NOT NULL DEFAULT 'manual'
);

-- Free-form knowledge: tips, weapon notes, vehicle tiers, wiki pages.
CREATE TABLE IF NOT EXISTS kb_docs (
    id        INTEGER PRIMARY KEY,
    title     TEXT NOT NULL,
    category  TEXT NOT NULL DEFAULT 'tip',
    body      TEXT NOT NULL,
    source    TEXT NOT NULL DEFAULT 'manual',
    UNIQUE (title, category)
);

-- Single row: what the player is carrying and what the police know.
CREATE TABLE IF NOT EXISTS profile (
    id                      INTEGER PRIMARY KEY CHECK (id = 1),
    unbanked_cash           INTEGER NOT NULL DEFAULT 0,
    cash_warning_threshold  INTEGER NOT NULL DEFAULT 5000,
    id_flags_json           TEXT NOT NULL DEFAULT '{"face":false,"outfit":false,"weapon":false,"vehicle":false}',
    wanted_level            INTEGER NOT NULL DEFAULT 0,
    active_vehicle          TEXT NOT NULL DEFAULT '',
    updated_at              TEXT
);

CREATE TABLE IF NOT EXISTS trunk_stashes (
    vehicle_name  TEXT PRIMARY KEY COLLATE NOCASE,
    items_json    TEXT NOT NULL DEFAULT '[]',
    updated_at    TEXT
);

CREATE TABLE IF NOT EXISTS clips (
    id          INTEGER PRIMARY KEY,
    filename    TEXT NOT NULL UNIQUE,
    thumb       TEXT,
    created_at  TEXT NOT NULL,
    duration    REAL NOT NULL DEFAULT 0,
    reason      TEXT NOT NULL DEFAULT 'manual',
    label       TEXT NOT NULL DEFAULT '',
    region      TEXT NOT NULL DEFAULT '',
    zone        TEXT NOT NULL DEFAULT '',
    transcript  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS alerts (
    id          INTEGER PRIMARY KEY,
    created_at  TEXT NOT NULL,
    kind        TEXT NOT NULL,
    priority    TEXT NOT NULL,
    text        TEXT NOT NULL,
    zone        TEXT NOT NULL DEFAULT '',
    item_id     TEXT,
    status      TEXT NOT NULL DEFAULT 'spoken'   -- spoken | shown | expired | dismissed
);
CREATE INDEX IF NOT EXISTS idx_alerts_created ON alerts(created_at);

-- One search index across items, missions and docs.
CREATE VIRTUAL TABLE IF NOT EXISTS kb_fts USING fts5(
    title,
    body,
    category UNINDEXED,
    ref_type UNINDEXED,
    ref_id   UNINDEXED,
    tokenize = 'porter unicode61 remove_diacritics 2'
);
