"""Shared test setup.

Several tests drop and recreate tables in ``TEST_DATABASE_URL``. Refuse any
database whose name does not end in ``_test`` before a single table is touched,
so a real database (for example ``gho``) cannot be wiped by mistake.
"""

import os

import psycopg.conninfo
import pytest


@pytest.fixture(autouse=True, scope="session")
def _guard_test_database() -> None:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        return
    name = str(psycopg.conninfo.conninfo_to_dict(url).get("dbname") or "")
    if not name.endswith("_test"):
        raise pytest.UsageError(
            f"TEST_DATABASE_URL points to database {name!r}; the tests drop tables "
            "in it. Use a database whose name ends in '_test'."
        )
