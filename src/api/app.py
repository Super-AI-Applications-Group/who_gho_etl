"""Read-only HTTP API over the ETL tables.

    uvicorn src.api.app:create_app --factory --host 0.0.0.0 --port 8000

Every request gets its own connection, opened read-only, so the API can never
write. Interactive docs are served at ``/docs``.
"""

import logging
from collections.abc import Iterator
from typing import Annotated, Any, LiteralString

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from pydantic import BaseModel

from src.etl.config import Settings

log = logging.getLogger(__name__)

MAX_LIMIT = 5000


class Health(BaseModel):
    status: str


class Readiness(BaseModel):
    status: str
    tables: dict[str, bool]


class IndicatorOut(BaseModel):
    code: str
    name: str
    language: str | None
    archived: bool


class CountryOut(BaseModel):
    code: str
    name: str
    region_code: str | None
    region_name: str | None


class ObservationOut(BaseModel):
    indicator_code: str
    country_code: str
    country_name: str | None
    region_name: str | None
    year: int
    dimension: str
    numeric_value: float | None
    value_text: str | None
    low: float | None
    high: float | None


class LatestOut(BaseModel):
    country_code: str
    country_name: str | None
    year: int
    dimension: str
    numeric_value: float | None
    value_text: str | None


# Optional filters use ``(%(x)s IS NULL OR ...)`` so every query is one static
# string, which keeps the SQL safe to build with psycopg parameters.
_INDICATORS: LiteralString = """
    SELECT code, name, language, archived FROM indicators
    WHERE (%(q)s::text IS NULL OR name ILIKE '%%' || %(q)s || '%%'
           OR code ILIKE '%%' || %(q)s || '%%')
      AND (%(include_archived)s OR NOT archived)
    ORDER BY code
    LIMIT %(limit)s OFFSET %(offset)s
"""

_COUNTRIES: LiteralString = """
    SELECT code, name, region_code, region_name FROM countries
    WHERE (%(q)s::text IS NULL OR name ILIKE '%%' || %(q)s || '%%'
           OR code ILIKE '%%' || %(q)s || '%%')
      AND (%(region)s::text IS NULL OR region_code = %(region)s)
    ORDER BY name
    LIMIT %(limit)s OFFSET %(offset)s
"""

_OBSERVATIONS: LiteralString = """
    SELECT o.indicator_code, o.country_code, c.name AS country_name,
           c.region_name, o.year, o.dimension, o.numeric_value,
           o.value_text, o.low, o.high
    FROM observations o
    LEFT JOIN countries c ON c.code = o.country_code
    WHERE (%(indicator)s::text IS NULL OR o.indicator_code = %(indicator)s)
      AND (%(countries)s::text[] IS NULL OR o.country_code = ANY(%(countries)s))
      AND (%(dimension)s::text IS NULL OR o.dimension = %(dimension)s)
      AND (%(from_year)s::int IS NULL OR o.year >= %(from_year)s)
      AND (%(to_year)s::int IS NULL OR o.year <= %(to_year)s)
    ORDER BY o.indicator_code, o.country_code, o.year, o.dimension
    LIMIT %(limit)s OFFSET %(offset)s
"""

# Which ETL tables exist. ``observations`` is required to serve data; the
# reference tables only add names, so their absence does not make the API unready.
_TABLES: LiteralString = """
    SELECT to_regclass('observations') IS NOT NULL AS observations,
           to_regclass('countries') IS NOT NULL AS countries,
           to_regclass('indicators') IS NOT NULL AS indicators
"""

# Latest year with a value, per country (one row per country and dimension
# value is picked by DISTINCT ON on the country).
_LATEST: LiteralString = """
    SELECT DISTINCT ON (o.country_code)
           o.country_code, c.name AS country_name, o.year, o.dimension,
           o.numeric_value, o.value_text
    FROM observations o
    LEFT JOIN countries c ON c.code = o.country_code
    WHERE o.indicator_code = %(indicator)s
      AND o.numeric_value IS NOT NULL
      AND (%(dimension)s::text IS NULL OR o.dimension = %(dimension)s)
    ORDER BY o.country_code, o.year DESC, o.dimension
"""


Conn = psycopg.Connection[dict[str, Any]]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(
        title="WHO GHO ETL API",
        version="0.3.0",
        description="Read-only search over the indicators, countries and observations.",
    )

    def get_conn() -> Iterator[Conn]:
        try:
            conn = Conn.connect(
                settings.database_url,
                row_factory=dict_row,
                connect_timeout=5,
                options="-c default_transaction_read_only=on",
            )
        except psycopg.OperationalError as exc:
            log.error("database connection failed: %s", exc)
            raise HTTPException(503, "database unavailable") from exc
        try:
            yield conn
        finally:
            conn.close()

    Db = Annotated[Conn, Depends(get_conn)]
    Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT)]
    Offset = Annotated[int, Query(ge=0)]

    @app.exception_handler(psycopg.Error)
    async def _db_error(request: Request, exc: psycopg.Error) -> JSONResponse:
        log.error("query failed on %s: %s", request.url.path, exc)
        return JSONResponse(
            status_code=503,
            content={
                "detail": "database query failed; has the ETL schema been loaded?"
            },
        )

    @app.get("/health", response_model=Health, tags=["meta"])
    def health() -> Health:
        """Liveness: the process is up. Does not touch the database."""
        return Health(status="ok")

    @app.get(
        "/readyz",
        response_model=Readiness,
        responses={503: {"model": Readiness}},
        tags=["meta"],
    )
    def readyz(conn: Db) -> JSONResponse | Readiness:
        """Readiness: the database answers and the ETL tables exist (503 otherwise)."""
        tables = dict(conn.execute(_TABLES).fetchone() or {})
        ready = bool(tables.get("observations"))
        body = Readiness(status="ready" if ready else "not ready", tables=tables)
        if ready:
            return body
        return JSONResponse(status_code=503, content=body.model_dump())

    @app.get("/indicators", response_model=list[IndicatorOut], tags=["indicators"])
    def indicators(
        conn: Db,
        q: Annotated[
            str | None, Query(min_length=1, description="Search code or name")
        ] = None,
        include_archived: bool = False,
        limit: Limit = 100,
        offset: Offset = 0,
    ) -> list[IndicatorOut]:
        rows = conn.execute(
            _INDICATORS,
            {
                "q": q,
                "include_archived": include_archived,
                "limit": limit,
                "offset": offset,
            },
        ).fetchall()
        return [IndicatorOut(**r) for r in rows]

    @app.get("/countries", response_model=list[CountryOut], tags=["countries"])
    def countries(
        conn: Db,
        q: Annotated[
            str | None, Query(min_length=1, description="Search code or name")
        ] = None,
        region: Annotated[
            str | None, Query(description="WHO region code, e.g. AMR")
        ] = None,
        limit: Limit = 100,
        offset: Offset = 0,
    ) -> list[CountryOut]:
        rows = conn.execute(
            _COUNTRIES,
            {"q": q, "region": region, "limit": limit, "offset": offset},
        ).fetchall()
        return [CountryOut(**r) for r in rows]

    @app.get(
        "/observations", response_model=list[ObservationOut], tags=["observations"]
    )
    def observations(
        conn: Db,
        indicator: Annotated[str | None, Query(description="Indicator code")] = None,
        country: Annotated[
            list[str] | None, Query(description="Country codes; repeat the parameter")
        ] = None,
        dimension: Annotated[
            str | None, Query(description="Exact dimension value")
        ] = None,
        from_year: Annotated[int | None, Query(ge=1900, le=2100)] = None,
        to_year: Annotated[int | None, Query(ge=1900, le=2100)] = None,
        limit: Limit = 1000,
        offset: Offset = 0,
    ) -> list[ObservationOut]:
        if from_year is not None and to_year is not None and from_year > to_year:
            raise HTTPException(422, "from_year must not be after to_year")
        rows = conn.execute(
            _OBSERVATIONS,
            {
                "indicator": indicator,
                "countries": country or None,
                "dimension": dimension,
                "from_year": from_year,
                "to_year": to_year,
                "limit": limit,
                "offset": offset,
            },
        ).fetchall()
        return [ObservationOut(**r) for r in rows]

    @app.get(
        "/indicators/{code}/latest",
        response_model=list[LatestOut],
        tags=["observations"],
    )
    def latest(
        code: str,
        conn: Db,
        dimension: Annotated[
            str | None, Query(description="Exact dimension value")
        ] = None,
    ) -> list[LatestOut]:
        """Most recent year with a value, for each country."""
        rows = conn.execute(
            _LATEST, {"indicator": code, "dimension": dimension}
        ).fetchall()
        return [LatestOut(**r) for r in rows]

    return app
