VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS editions (
    edition TEXT PRIMARY KEY,
    label TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    receipt_id TEXT PRIMARY KEY,
    edition TEXT NOT NULL REFERENCES editions(edition),
    region TEXT NOT NULL CHECK(region IN ('north','south')),
    completed INTEGER NOT NULL CHECK(completed IN (0,1)),
    sequence INTEGER NOT NULL CHECK(sequence > 0),
    source TEXT NOT NULL,
    received TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS receipts_edition_region
    ON receipts(edition, region, receipt_id);
CREATE TABLE IF NOT EXISTS print_orders (
    order_id TEXT PRIMARY KEY,
    north_copies INTEGER NOT NULL CHECK(north_copies BETWEEN 0 AND 1000),
    south_copies INTEGER NOT NULL CHECK(south_copies BETWEEN 0 AND 1000),
    note_text TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK(north_copies + south_copies = 1000)
);
CREATE TABLE IF NOT EXISTS adopted_order (
    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
    order_id TEXT NOT NULL REFERENCES print_orders(order_id),
    actor TEXT NOT NULL,
    adopted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS journal (
    event INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS requests (
    actor TEXT NOT NULL,
    key TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    response TEXT NOT NULL,
    PRIMARY KEY (actor, key)
);
"""
