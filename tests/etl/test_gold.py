"""Integration test for the gold view. Needs TEST_DATABASE_URL (see conftest)."""

import os

import psycopg
import pytest

from src.etl.domain import Country, Observation, Population
from src.etl.gold import refresh_gold
from src.etl.load import PostgresLoader, PostgresReferenceLoader

TEST_URL = os.environ.get("TEST_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(not TEST_URL, reason="TEST_DATABASE_URL not set")


def test_gold_keeps_countries_only_and_joins_names():
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP VIEW IF EXISTS gold_observations")
        conn.execute("DROP TABLE IF EXISTS observations")
        conn.execute("DROP TABLE IF EXISTS countries")
        conn.execute("DROP TABLE IF EXISTS schema_migrations")
    reference = PostgresReferenceLoader(TEST_URL)
    reference.save_countries([Country("URY", "Uruguay", "AMR", "Americas")])
    reference.save_population([Population("URY", 2020, 3_000_000.0)])
    reference.close()
    loader = PostgresLoader(TEST_URL)
    loader.load(
        [
            Observation(
                "HIV_1", "URY", 2020, "", 5.0, "5", None, None, spatial_type="COUNTRY"
            ),
            Observation(
                "HIV_1", "AMR", 2020, "", 9.0, "9", None, None, spatial_type="REGION"
            ),
        ]
    )
    loader.close()

    refresh_gold(TEST_URL)

    with psycopg.connect(TEST_URL) as conn:
        rows = conn.execute(
            "SELECT indicator_code, country_code, country_name, region_name, numeric_value, population "
            "FROM gold_observations"
        ).fetchall()
    assert rows == [("HIV_1", "URY", "Uruguay", "Americas", 5.0, 3_000_000.0)]
    # The view depends on observations; drop it so later tests can drop the table.
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP VIEW IF EXISTS gold_observations")
