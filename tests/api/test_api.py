"""Tests for the read-only query API.

Tests that need data run only when TEST_DATABASE_URL is set. Their tables
(observations, countries, indicators) are dropped and reseeded before each test,
so never point this at a database with real data.
"""

import os
from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.etl.config import Settings
from src.etl.domain import Country, Indicator, Observation
from src.etl.load import PostgresLoader, PostgresReferenceLoader

TEST_URL = os.environ.get("TEST_DATABASE_URL", "")
needs_db = pytest.mark.skipif(not TEST_URL, reason="TEST_DATABASE_URL not set")


def _obs(indicator, country, year, value, dimension="") -> Observation:
    return Observation(indicator, country, year, dimension, value, None, None, None)


@pytest.fixture
def client() -> Iterator[TestClient]:
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        for table in ("schema_migrations", "observations", "countries", "indicators"):
            conn.execute(f"DROP TABLE IF EXISTS {table}")
    loader = PostgresLoader(TEST_URL)
    reference = PostgresReferenceLoader(TEST_URL)
    try:
        reference.save_countries(
            [
                Country("ARG", "Argentina", "AMR", "Americas"),
                Country("URY", "Uruguay", "AMR", "Americas"),
                Country("FRA", "France", "EUR", "Europe"),
            ]
        )
        reference.save_indicators(
            [
                Indicator("IND_A", "HIV cases", "EN", False),
                Indicator("OLD", "Archived, see IND_A", "EN", True),
            ]
        )
        loader.load(
            [
                _obs("IND_A", "ARG", 2020, 1.0),
                _obs("IND_A", "ARG", 2021, 2.0),
                _obs("IND_A", "ARG", 2021, 3.0, dimension="Male"),
                _obs("IND_A", "URY", 2019, 5.0),
                _obs("IND_A", "FRA", 2018, None),
            ]
        )
    finally:
        loader.close()
        reference.close()
    settings = Settings.from_env({"DATABASE_URL": TEST_URL})
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_health_is_up_without_a_database():
    settings = Settings.from_env({"DATABASE_URL": "postgresql://u:p@127.0.0.1:1/none"})
    with TestClient(create_app(settings)) as unreachable:
        assert unreachable.get("/health").json() == {"status": "ok"}


def test_unreachable_database_returns_503():
    settings = Settings.from_env({"DATABASE_URL": "postgresql://u:p@127.0.0.1:1/none"})
    with TestClient(create_app(settings)) as unreachable:
        response = unreachable.get("/readyz")
    assert response.status_code == 503


def test_openapi_docs_are_served():
    settings = Settings.from_env({"DATABASE_URL": "postgresql://u:p@127.0.0.1:1/none"})
    with TestClient(create_app(settings)) as unreachable:
        assert unreachable.get("/docs").status_code == 200
        paths = unreachable.get("/openapi.json").json()["paths"]
    assert {"/health", "/indicators", "/countries", "/observations"} <= set(paths)


@needs_db
def test_readyz_reports_tables_when_ready(client):
    body = client.get("/readyz").json()
    assert body["status"] == "ready"
    assert body["tables"] == {
        "observations": True,
        "countries": True,
        "indicators": True,
    }


@needs_db
def test_readyz_is_503_when_observations_missing(client):
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS observations")
    response = client.get("/readyz")
    assert response.status_code == 503
    assert response.json()["tables"]["observations"] is False


@needs_db
def test_indicator_search_hides_archived_by_default(client):
    codes = [i["code"] for i in client.get("/indicators").json()]
    assert codes == ["IND_A"]
    everything = client.get("/indicators", params={"include_archived": True}).json()
    assert [i["code"] for i in everything] == ["IND_A", "OLD"]


@needs_db
def test_indicator_search_matches_name_case_insensitively(client):
    found = client.get("/indicators", params={"q": "hiv"}).json()
    assert [i["code"] for i in found] == ["IND_A"]


@needs_db
def test_country_search_and_region_filter(client):
    americas = client.get("/countries", params={"region": "AMR"}).json()
    assert [c["code"] for c in americas] == ["ARG", "URY"]
    assert client.get("/countries", params={"q": "franc"}).json()[0]["code"] == "FRA"


@needs_db
def test_observations_join_country_names_and_filter(client):
    rows = client.get(
        "/observations", params={"indicator": "IND_A", "country": "ARG"}
    ).json()
    assert [(r["year"], r["dimension"]) for r in rows] == [
        (2020, ""),
        (2021, ""),
        (2021, "Male"),
    ]
    assert rows[0]["country_name"] == "Argentina"
    assert rows[0]["region_name"] == "Americas"


@needs_db
def test_observations_multiple_countries_and_year_range(client):
    rows = client.get(
        "/observations",
        params=[
            ("country", "ARG"),
            ("country", "URY"),
            ("from_year", 2020),
            ("to_year", 2021),
        ],
    ).json()
    assert [(r["country_code"], r["year"]) for r in rows] == [
        ("ARG", 2020),
        ("ARG", 2021),
        ("ARG", 2021),
    ]


@needs_db
def test_observations_dimension_filter_and_paging(client):
    male = client.get("/observations", params={"dimension": "Male"}).json()
    assert [r["numeric_value"] for r in male] == [3.0]
    page = client.get("/observations", params={"limit": 2, "offset": 1}).json()
    assert len(page) == 2


@needs_db
def test_latest_value_per_country_skips_missing_values(client):
    latest = client.get("/indicators/IND_A/latest").json()
    by_country = {r["country_code"]: r for r in latest}
    assert by_country["ARG"]["year"] == 2021
    assert by_country["URY"]["numeric_value"] == 5.0
    assert "FRA" not in by_country  # its only value is null


@needs_db
@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/observations", {"from_year": 2022, "to_year": 2020}),
        ("/observations", {"limit": 5001}),
        ("/observations", {"limit": 0}),
        ("/indicators", {"q": ""}),
        ("/observations", {"from_year": "abc"}),
    ],
)
def test_invalid_input_is_rejected(client, path, params):
    assert client.get(path, params=params).status_code == 422
