"""
SQLite database setup for FoodMap.
All scrapers write through the helpers here.
"""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "foodmap.db"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS food_insecurity (
                id          INTEGER PRIMARY KEY,
                source      TEXT NOT NULL,
                year        INTEGER NOT NULL,
                county_fips TEXT NOT NULL,
                county_name TEXT NOT NULL,
                metric      TEXT NOT NULL,   -- e.g. 'insecurity_rate', 'snap_rate'
                value       REAL NOT NULL,
                unit        TEXT,            -- e.g. 'percent', 'count'
                fetched_at  TEXT DEFAULT (datetime('now')),
                UNIQUE(source, year, county_fips, metric)
            );

            CREATE TABLE IF NOT EXISTS food_sites (
                id          INTEGER PRIMARY KEY,
                name        TEXT NOT NULL,
                type        TEXT,            -- 'food_bank', 'pantry', 'soup_kitchen'
                address     TEXT,
                lat         REAL,
                lon         REAL,
                zip_code    TEXT,
                phone       TEXT,
                source      TEXT,
                fetched_at  TEXT DEFAULT (datetime('now')),
                UNIQUE(name, address)
            );

            CREATE TABLE IF NOT EXISTS census_tracts (
                id              INTEGER PRIMARY KEY,
                tract_id        TEXT NOT NULL UNIQUE,
                county_fips     TEXT NOT NULL,
                population      INTEGER,
                median_income   REAL,
                poverty_rate    REAL,
                snap_households INTEGER,
                year            INTEGER,
                fetched_at      TEXT DEFAULT (datetime('now'))
            );
        """)
    print(f"Database ready at {DB_PATH}")


if __name__ == "__main__":
    init_db()
