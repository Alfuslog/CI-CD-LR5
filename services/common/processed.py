"""Идемпотентная обработка входящих событий."""
from __future__ import annotations

from .db import Database
from .util import now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS processed_events (
    event_id TEXT NOT NULL,
    consumer TEXT NOT NULL,
    processed_at TEXT NOT NULL,
    PRIMARY KEY (event_id, consumer)
);
"""


def ensure_table(db: Database) -> None:
    db.init(SCHEMA)


def is_processed(db: Database, event_id: str, consumer: str) -> bool:
    row = db.query_one(
        "SELECT 1 FROM processed_events WHERE event_id = ? AND consumer = ?",
        (event_id, consumer),
    )
    return row is not None


def mark_processed(db: Database, event_id: str, consumer: str) -> None:
    db.execute(
        "INSERT OR IGNORE INTO processed_events (event_id, consumer, processed_at) VALUES (?, ?, ?)",
        (event_id, consumer, now_iso()),
    )
