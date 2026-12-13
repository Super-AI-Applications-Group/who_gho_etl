"""Write observations to storage. Each target implements ``Loader``."""

from collections.abc import Iterable
from datetime import datetime
from typing import LiteralString, Protocol

import psycopg

from src.etl.domain import Country, Indicator, Observation


class Loader(Protocol):
    def load(self, observations: Iterable[Observation]) -> int:
        """Store the observations and return how many were written."""
        ...

    def close(self) -> None: ...


class PostgresLoader:
    """Upserts observations into PostgreSQL, keyed by indicator, country, year and dimension.

    Re-running the pipeline updates existing rows instead of duplicating them.
    """

    SCHEMA: LiteralString = """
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
        ALTER TABLE observations ADD COLUMN IF NOT EXISTS dimension_type TEXT;
        ALTER TABLE observations ADD COLUMN IF NOT EXISTS spatial_type TEXT;
        ALTER TABLE observations ADD COLUMN IF NOT EXISTS data_source TEXT;
        ALTER TABLE observations ADD COLUMN IF NOT EXISTS comments TEXT;
        ALTER TABLE observations ADD COLUMN IF NOT EXISTS source_updated TIMESTAMPTZ
    """

    _UPSERT: LiteralString = """
        INSERT INTO observations
            (indicator_code, country_code, year, dimension,
             numeric_value, value_text, low, high,
             dimension_type, spatial_type, data_source, comments, source_updated)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (indicator_code, country_code, year, dimension) DO UPDATE SET
            numeric_value  = EXCLUDED.numeric_value,
            value_text     = EXCLUDED.value_text,
            low            = EXCLUDED.low,
            high           = EXCLUDED.high,
            dimension_type = EXCLUDED.dimension_type,
            spatial_type   = EXCLUDED.spatial_type,
            data_source    = EXCLUDED.data_source,
            comments       = EXCLUDED.comments,
            source_updated = EXCLUDED.source_updated
    """

    RUNS_SCHEMA: LiteralString = """
        CREATE TABLE IF NOT EXISTS load_runs (
            id         BIGSERIAL PRIMARY KEY,
            started_at TIMESTAMPTZ NOT NULL,
            finished_at TIMESTAMPTZ NOT NULL,
            status     TEXT NOT NULL,
            indicators TEXT[] NOT NULL DEFAULT '{}'
        )
    """

    _RUN_INSERT: LiteralString = """
        INSERT INTO load_runs (started_at, finished_at, status, indicators)
        VALUES (%s, %s, %s, %s)
    """

    _LOADED_QUERY: LiteralString = """
        SELECT DISTINCT unnest(indicators) FROM load_runs
    """

    def __init__(self, database_url: str) -> None:
        self._conn = psycopg.connect(database_url)
        with self._conn.transaction(), self._conn.cursor() as cur:
            cur.execute(self.SCHEMA)
            cur.execute(self.RUNS_SCHEMA)

    def loaded_indicators(self) -> set[str]:
        """Indicators that loaded successfully in some earlier run."""
        with self._conn.transaction(), self._conn.cursor() as cur:
            cur.execute(self._LOADED_QUERY)
            return {row[0] for row in cur.fetchall()}

    def record_run(
        self,
        started_at: datetime,
        finished_at: datetime,
        status: str,
        indicators: list[str],
    ) -> None:
        """Log one run; ``indicators`` are the ones that loaded successfully."""
        with self._conn.transaction(), self._conn.cursor() as cur:
            cur.execute(self._RUN_INSERT, (started_at, finished_at, status, indicators))

    def load(self, observations: Iterable[Observation]) -> int:
        rows = [
            (
                o.indicator_code,
                o.country_code,
                o.year,
                o.dimension,
                o.numeric_value,
                o.value_text,
                o.low,
                o.high,
                o.dimension_type,
                o.spatial_type,
                o.data_source,
                o.comments,
                o.source_updated,
            )
            for o in observations
        ]
        if rows:
            with self._conn.transaction(), self._conn.cursor() as cur:
                cur.executemany(self._UPSERT, rows)
        return len(rows)

    def close(self) -> None:
        self._conn.close()


class PostgresReferenceLoader:
    """Upserts reference tables into PostgreSQL, keyed by their code."""

    COUNTRIES_SCHEMA: LiteralString = """
        CREATE TABLE IF NOT EXISTS countries (
            code        TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            region_code TEXT,
            region_name TEXT
        )
    """

    _COUNTRIES_UPSERT: LiteralString = """
        INSERT INTO countries (code, name, region_code, region_name)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (code) DO UPDATE SET
            name        = EXCLUDED.name,
            region_code = EXCLUDED.region_code,
            region_name = EXCLUDED.region_name
    """

    INDICATORS_SCHEMA: LiteralString = """
        CREATE TABLE IF NOT EXISTS indicators (
            code     TEXT PRIMARY KEY,
            name     TEXT NOT NULL,
            language TEXT,
            archived BOOLEAN NOT NULL DEFAULT FALSE
        )
    """

    _INDICATORS_UPSERT: LiteralString = """
        INSERT INTO indicators (code, name, language, archived)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (code) DO UPDATE SET
            name     = EXCLUDED.name,
            language = EXCLUDED.language,
            archived = EXCLUDED.archived
    """

    def __init__(self, database_url: str) -> None:
        self._conn = psycopg.connect(database_url)
        with self._conn.transaction(), self._conn.cursor() as cur:
            cur.execute(self.COUNTRIES_SCHEMA)
            cur.execute(self.INDICATORS_SCHEMA)

    def save_indicators(self, indicators: Iterable[Indicator]) -> int:
        rows = [(i.code, i.name, i.language, i.archived) for i in indicators]
        if rows:
            with self._conn.transaction(), self._conn.cursor() as cur:
                cur.executemany(self._INDICATORS_UPSERT, rows)
        return len(rows)

    def save_countries(self, countries: Iterable[Country]) -> int:
        rows = [(c.code, c.name, c.region_code, c.region_name) for c in countries]
        if rows:
            with self._conn.transaction(), self._conn.cursor() as cur:
                cur.executemany(self._COUNTRIES_UPSERT, rows)
        return len(rows)

    def close(self) -> None:
        self._conn.close()
