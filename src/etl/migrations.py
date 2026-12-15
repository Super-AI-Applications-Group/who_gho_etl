"""Versioned database schema.

Each migration runs once, in order, inside one transaction, and is recorded in
``schema_migrations``. To change the schema, append a new migration; never edit
one that has already shipped. A database whose version is newer than this code
is refused, so an old ETL never writes into a schema it does not understand.
"""

from typing import LiteralString

import psycopg

Migration = tuple[int, str, LiteralString]

MIGRATIONS: tuple[Migration, ...] = (
    (
        1,
        "base tables: observations, load_runs, countries, indicators",
        """
        CREATE TABLE IF NOT EXISTS observations (
            indicator_code TEXT NOT NULL,
            country_code   TEXT NOT NULL,
            year           INTEGER NOT NULL,
            dimension      TEXT NOT NULL DEFAULT '',
            numeric_value  DOUBLE PRECISION,
            value_text     TEXT,
            low            DOUBLE PRECISION,
            high           DOUBLE PRECISION,
            PRIMARY KEY (indicator_code, country_code, year, dimension)
        );
        CREATE TABLE IF NOT EXISTS load_runs (
            id          BIGSERIAL PRIMARY KEY,
            started_at  TIMESTAMPTZ NOT NULL,
            finished_at TIMESTAMPTZ NOT NULL,
            status      TEXT NOT NULL,
            indicators  TEXT[] NOT NULL DEFAULT '{}'
        );
        CREATE TABLE IF NOT EXISTS countries (
            code        TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            region_code TEXT,
            region_name TEXT
        );
        CREATE TABLE IF NOT EXISTS indicators (
            code     TEXT PRIMARY KEY,
            name     TEXT NOT NULL,
            language TEXT,
            archived BOOLEAN NOT NULL DEFAULT FALSE
        )
        """,
    ),
    (
        2,
        "observation provenance columns",
        """
        ALTER TABLE observations ADD COLUMN IF NOT EXISTS dimension_type TEXT;
        ALTER TABLE observations ADD COLUMN IF NOT EXISTS spatial_type TEXT;
        ALTER TABLE observations ADD COLUMN IF NOT EXISTS data_source TEXT;
        ALTER TABLE observations ADD COLUMN IF NOT EXISTS comments TEXT;
        ALTER TABLE observations ADD COLUMN IF NOT EXISTS source_updated TIMESTAMPTZ
        """,
    ),
    (
        3,
        "population from the World Bank, for per-100,000 rates",
        """
        CREATE TABLE IF NOT EXISTS population (
            country_code TEXT NOT NULL,
            year         INTEGER NOT NULL,
            population   DOUBLE PRECISION NOT NULL,
            PRIMARY KEY (country_code, year)
        )
        """,
    ),
)

LATEST_VERSION = MIGRATIONS[-1][0]

# Arbitrary key for the advisory lock that stops two loaders migrating at once.
_LOCK_KEY = 4_747_880_001

_LEDGER: LiteralString = """
    CREATE TABLE IF NOT EXISTS schema_migrations (
        version     INTEGER PRIMARY KEY,
        description TEXT NOT NULL,
        applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
"""


def migrate(conn: psycopg.Connection) -> int:
    """Apply the pending migrations and return the schema version now in place."""
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))
        cur.execute(_LEDGER)
        cur.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations")
        row = cur.fetchone() or (0,)
        current = int(row[0])
        if current > LATEST_VERSION:
            raise RuntimeError(
                f"database schema is version {current}, newer than this ETL "
                f"(version {LATEST_VERSION}); upgrade the ETL"
            )
        for version, description, sql in MIGRATIONS:
            if version <= current:
                continue
            cur.execute(sql)
            cur.execute(
                "INSERT INTO schema_migrations (version, description) VALUES (%s, %s)",
                (version, description),
            )
    return LATEST_VERSION
