"""Gold layer: a view shaped for the dashboard, built from silver.

``gold_observations`` joins ``observations`` (silver) with the country names and
keeps only country-level rows, so WHO regions and income groups never mix into
country comparisons. Views hold no data: they are dropped and recreated after
every load, so they cannot go stale, and the dashboard reads only them.
"""

from typing import LiteralString

import psycopg

GOLD_VIEW: LiteralString = """
    CREATE VIEW gold_observations AS
    SELECT o.indicator_code,
           o.dimension,
           o.country_code,
           coalesce(c.name, o.country_code) AS country_name,
           c.region_name,
           o.year,
           o.numeric_value,
           o.value_text,
           o.low,
           o.high,
           p.population
    FROM observations o
    LEFT JOIN countries c ON c.code = o.country_code
    LEFT JOIN population p ON p.country_code = o.country_code AND p.year = o.year
    WHERE o.spatial_type = 'COUNTRY'
"""


def refresh_gold(database_url: str) -> None:
    """Recreate the gold views in one transaction."""
    with psycopg.connect(database_url) as conn, conn.transaction():
        conn.execute("DROP VIEW IF EXISTS gold_observations")
        conn.execute(GOLD_VIEW)
