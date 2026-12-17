"""Population from the World Bank: the second source, used as the rate denominator.

Not part of the GHO observations pipeline. Its rows are keyed by ISO3 code, the
same code GHO uses for countries, so the gold view joins them on country and year.
"""

from collections.abc import Iterable
from typing import Protocol

from src.etl.bronze import BronzeStore
from src.etl.domain import Population
from src.etl.extract import ExtractError
from src.etl.http import FetchError, JsonFetcher

BASE_URL = "https://api.worldbank.org/v2"
INDICATOR = "SP.POP.TOTL"  # World Bank: Population, total
BRONZE_NAME = f"WB_{INDICATOR}"  # folder name in the bronze layer


class PopulationLoader(Protocol):
    def save_population(self, rows: Iterable[Population]) -> int: ...


class WorldBankSource:
    """Reads total population for every country and year from the World Bank API."""

    def __init__(
        self,
        fetcher: JsonFetcher,
        base_url: str = BASE_URL,
        bronze: BronzeStore | None = None,
    ) -> None:
        self._fetcher = fetcher
        self._base_url = base_url.rstrip("/")
        self._bronze = bronze

    def population(self) -> list[Population]:
        # shortcut: one request, per_page=30000 (the feed has ~17,600 rows). Add paging if it outgrows that.
        url = f"{self._base_url}/country/all/indicator/{INDICATOR}"
        try:
            payload = self._fetcher.get_json(
                url, {"format": "json", "per_page": "30000"}
            )
        except FetchError as exc:
            raise ExtractError(f"{BRONZE_NAME}: {exc}") from exc
        # Success is [meta, rows]; an error comes back as a list of messages.
        if not (
            isinstance(payload, list)
            and len(payload) == 2
            and isinstance(payload[1], list)
        ):
            raise ExtractError(f"{BRONZE_NAME}: unexpected response shape")
        if self._bronze is not None:
            self._bronze.save_page(
                BRONZE_NAME,
                0,
                payload,
                raw_body=getattr(self._fetcher, "last_raw_body", None),
            )

        rows = []
        for row in payload[1]:
            code = row.get(
                "countryiso3code"
            )  # aggregates (WLD, AFE...) keep their own code
            value = row.get("value")
            if not code or value is None:
                continue
            try:
                year = int(row["date"])
            except (KeyError, TypeError, ValueError):
                continue
            rows.append(Population(code, year, float(value)))
        return rows


def refresh_population(source: WorldBankSource, loader: PopulationLoader) -> int:
    """Load every population row from the source; returns how many rows were written."""
    return loader.save_population(source.population())
