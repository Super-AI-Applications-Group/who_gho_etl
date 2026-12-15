"""Integration tests for PostgresLoader.

They need a PostgreSQL database and run only when TEST_DATABASE_URL is set.
The test database's ``observations`` table is dropped before each test, so
never point this at a database with real data.
"""

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import LiteralString

import psycopg
import pytest

from src.etl.domain import Country, Indicator, Observation
from src.etl.load import PostgresLoader, PostgresReferenceLoader

TEST_URL = os.environ.get("TEST_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(not TEST_URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture
def loader() -> Iterator[PostgresLoader]:
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS observations")
        conn.execute("DROP TABLE IF EXISTS schema_migrations")
    instance = PostgresLoader(TEST_URL)
    yield instance
    instance.close()


def _obs(value: float | None, text: str = "x", dimension: str = "") -> Observation:
    return Observation(
        "HIV_0000000026", "URY", 2020, dimension, value, text, None, None
    )


def _rows(
    sql: LiteralString = "SELECT numeric_value, value_text FROM observations",
) -> list[tuple]:
    with psycopg.connect(TEST_URL) as conn:
        return conn.execute(sql).fetchall()


def test_creates_table_and_inserts(loader: PostgresLoader):
    assert loader.load([_obs(1.0)]) == 1
    assert _rows() == [(1.0, "x")]


def test_rerun_updates_instead_of_duplicating(loader: PostgresLoader):
    loader.load([_obs(1.0, "old")])
    loader.load([_obs(2.0, "new")])
    assert _rows() == [(2.0, "new")]


def test_dimension_is_part_of_the_key(loader: PostgresLoader):
    loader.load([_obs(1.0, dimension="Male"), _obs(2.0, dimension="Female")])
    assert _rows("SELECT COUNT(*) FROM observations") == [(2,)]


def test_empty_batch_writes_nothing(loader: PostgresLoader):
    assert loader.load([]) == 0
    assert _rows("SELECT COUNT(*) FROM observations") == [(0,)]


@pytest.fixture
def reference_loader() -> Iterator[PostgresReferenceLoader]:
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS countries")
        conn.execute("DROP TABLE IF EXISTS indicators")
        conn.execute("DROP TABLE IF EXISTS load_runs")
        conn.execute("DROP TABLE IF EXISTS schema_migrations")
    instance = PostgresReferenceLoader(TEST_URL)
    yield instance
    instance.close()


def test_countries_upsert_by_code(reference_loader):
    reference_loader.save_countries([Country("URY", "Uruguay", "AMR", "Americas")])
    reference_loader.save_countries(
        [
            Country("URY", "Uruguay (renamed)", "AMR", "Americas"),
            Country("ARG", "Argentina", None, None),
        ]
    )
    with psycopg.connect(TEST_URL) as conn:
        rows = conn.execute("SELECT code, name FROM countries ORDER BY code").fetchall()
    assert rows == [("ARG", "Argentina"), ("URY", "Uruguay (renamed)")]


def test_indicators_upsert_by_code_and_keep_archived_flag(reference_loader):
    reference_loader.save_indicators(
        [Indicator("HIV_0000000026", "New infections", "EN", False)]
    )
    reference_loader.save_indicators(
        [
            Indicator("HIV_0000000026", "Number of new HIV infections", "EN", False),
            Indicator("OLD_CODE", "Archived, see NEW_CODE", "EN", True),
        ]
    )
    with psycopg.connect(TEST_URL) as conn:
        rows = conn.execute(
            "SELECT code, name, archived FROM indicators ORDER BY code"
        ).fetchall()
    assert rows == [
        ("HIV_0000000026", "Number of new HIV infections", False),
        ("OLD_CODE", "Archived, see NEW_CODE", True),
    ]


def test_run_log_reports_indicators_that_loaded():
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS load_runs")
        conn.execute("DROP TABLE IF EXISTS schema_migrations")
    loader = PostgresLoader(TEST_URL)
    try:
        assert loader.loaded_indicators() == set()
        loader.record_run(now, now, "partial", ["A", "B"])
        loader.record_run(now, now, "ok", ["B", "C"])
        assert loader.loaded_indicators() == {"A", "B", "C"}
    finally:
        loader.close()


def test_migrations_are_recorded_once_and_newer_schema_is_refused():
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS schema_migrations")
    PostgresLoader(TEST_URL).close()
    assert _rows("SELECT version FROM schema_migrations ORDER BY version") == [
        (1,),
        (2,),
        (3,),
    ]
    PostgresLoader(TEST_URL).close()
    assert _rows("SELECT count(*) FROM schema_migrations") == [(3,)]
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO schema_migrations (version, description) VALUES (99, 'future')"
        )
    with pytest.raises(RuntimeError, match="newer than this ETL"):
        PostgresLoader(TEST_URL)


def test_upgrades_existing_table_and_stores_provenance():
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS observations")
        conn.execute("DROP TABLE IF EXISTS schema_migrations")
        # The table as it was before the provenance columns existed.
        conn.execute(
            """
            CREATE TABLE observations (
                indicator_code TEXT NOT NULL, country_code TEXT NOT NULL,
                year INTEGER NOT NULL, dimension TEXT NOT NULL DEFAULT '',
                numeric_value DOUBLE PRECISION, value_text TEXT,
                low DOUBLE PRECISION, high DOUBLE PRECISION,
                PRIMARY KEY (indicator_code, country_code, year, dimension))
            """
        )
    stamp = datetime(2026, 10, 6, 15, 21, 51, tzinfo=UTC)
    observation = Observation(
        "HIV_0000000026",
        "URY",
        2020,
        "SEX_MLE/AGEGROUP_15",
        1.0,
        "1",
        None,
        None,
        dimension_type="SEX/AGEGROUP",
        spatial_type="COUNTRY",
        data_source="DATASOURCE_X",
        comments="note",
        source_updated=stamp,
    )
    loader = PostgresLoader(TEST_URL)
    try:
        loader.load([observation])
    finally:
        loader.close()
    rows = _rows(
        "SELECT dimension, dimension_type, spatial_type, data_source, comments, "
        "source_updated FROM observations"
    )
    assert rows == [
        (
            "SEX_MLE/AGEGROUP_15",
            "SEX/AGEGROUP",
            "COUNTRY",
            "DATASOURCE_X",
            "note",
            stamp,
        )
    ]
