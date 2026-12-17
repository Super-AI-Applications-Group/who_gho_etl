"""Orchestrates extract, transform and load for a list of indicators."""

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import batched

from src.etl.domain import Observation
from src.etl.extract import ExtractError, Extractor
from src.etl.load import Loader
from src.etl.transform import RejectedRecord, Transformer


@dataclass
class RunStats:
    records_read: int = 0
    observations_loaded: int = 0
    indicators_ok: list[str] = field(default_factory=list)
    indicators_failed: dict[str, str] = field(default_factory=dict)
    rejected: dict[str, int] = field(default_factory=dict)  # reason -> count


def since_year(refresh_years: int, current_year: int) -> int:
    """First year of the refresh window: the current year and the N-1 before it."""
    return current_year - refresh_years + 1


class Pipeline:
    """Runs the ETL for each indicator.

    The pipeline only knows the three interfaces, so a new source, transform
    or target can be swapped in without changing this class.
    """

    def __init__(
        self,
        extractor: Extractor,
        transformer: Transformer,
        loader: Loader,
        batch_size: int = 1000,
        fail_fast: bool = True,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self._extractor = extractor
        self._transformer = transformer
        self._loader = loader
        self._batch_size = batch_size
        self._fail_fast = fail_fast

    def run(
        self, indicators: Iterable[str], since_years: Mapping[str, int] | None = None
    ) -> RunStats:
        """Load each indicator. Indicators missing from ``since_years`` load in full."""
        since = since_years or {}
        stats = RunStats()
        for indicator in indicators:
            try:
                for batch in batched(
                    self._observations(indicator, since.get(indicator), stats),
                    self._batch_size,
                ):
                    stats.observations_loaded += self._loader.load(batch)
            except ExtractError as exc:
                stats.indicators_failed[indicator] = str(exc)
                if self._fail_fast:
                    break
            else:
                stats.indicators_ok.append(indicator)
        return stats

    def _observations(
        self, indicator: str, since_year_: int | None, stats: RunStats
    ) -> Iterator[Observation]:
        # One row per (country, year, dimension) per indicator. The last copy wins,
        # so a replay from bronze (oldest run first) keeps the newest revision.
        # Earlier copies are counted as "duplicate key". Buffers the indicator in memory.
        latest: dict[tuple[str, int, str], Observation] = {}
        for record in self._extractor.extract(indicator, since_year_):
            stats.records_read += 1
            try:
                observation = self._transformer.transform(record)
            except RejectedRecord as exc:
                stats.rejected[exc.reason] = stats.rejected.get(exc.reason, 0) + 1
                continue
            key = (observation.country_code, observation.year, observation.dimension)
            if key in latest:
                stats.rejected["duplicate key"] = (
                    stats.rejected.get("duplicate key", 0) + 1
                )
            latest[key] = observation
        yield from latest.values()
