"""Reference tables from the GHO dimensions (countries, later indicators).

These are small lookup tables, separate from the observations pipeline. They
are refreshed on demand with ``--refresh-reference`` and upserted by code.
"""

from collections.abc import Iterable
from typing import Protocol, TypedDict, cast

from src.etl.domain import Country
from src.etl.extract import ExtractError
from src.etl.http import FetchError, JsonFetcher


class CountryRecord(TypedDict, total=False):
    """Fields of one row of ``DIMENSION/COUNTRY/DimensionValues`` that we use."""

    Code: str
    Title: str
    ParentCode: str | None
    ParentTitle: str | None


class ReferenceLoader(Protocol):
    def save_countries(self, countries: Iterable[Country]) -> int: ...

    def close(self) -> None: ...


class GhoReferenceSource:
    """Reads reference dimensions from the GHO OData API."""

    COUNTRY_PATH = "DIMENSION/COUNTRY/DimensionValues"

    def __init__(self, fetcher: JsonFetcher, base_url: str) -> None:
        self._fetcher = fetcher
        self._base_url = base_url.rstrip("/")

    def countries(self) -> list[Country]:
        rows = self._get_values(self.COUNTRY_PATH)
        countries = []
        for row in rows:
            code = row.get("Code")
            if not code:
                continue  # without a code the row cannot be keyed
            countries.append(
                Country(
                    code=code,
                    name=row.get("Title") or code,
                    region_code=row.get("ParentCode"),
                    region_name=row.get("ParentTitle"),
                )
            )
        return countries

    def _get_values(self, path: str) -> list[CountryRecord]:
        url = f"{self._base_url}/{path}"
        try:
            payload = self._fetcher.get_json(url, {})
        except FetchError as exc:
            raise ExtractError(f"{path}: {exc}") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("value"), list):
            raise ExtractError(f"{path}: unexpected response shape")
        return cast(list[CountryRecord], payload["value"])


def refresh_countries(source: GhoReferenceSource, loader: ReferenceLoader) -> int:
    """Load every country from the source; returns how many rows were written."""
    return loader.save_countries(source.countries())
