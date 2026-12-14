from collections.abc import Iterable, Iterator

from src.etl.domain import Observation
from src.etl.extract import ExtractError, GhoRecord
from src.etl.pipeline import Pipeline, since_year
from src.etl.transform import GhoTransformer


class FakeExtractor:
    def __init__(
        self, data: dict[str, list[GhoRecord]], broken: frozenset[str] = frozenset()
    ) -> None:
        self.data = data
        self.broken = broken
        self.since: dict[str, int | None] = {}

    def extract(
        self, indicator: str, since_year: int | None = None
    ) -> Iterator[GhoRecord]:
        self.since[indicator] = since_year
        if indicator in self.broken:
            raise ExtractError(f"{indicator}: boom")
        yield from self.data.get(indicator, [])


class FakeLoader:
    def __init__(self) -> None:
        self.batches: list[list[Observation]] = []
        self.closed = False

    def load(self, observations: Iterable[Observation]) -> int:
        batch = list(observations)
        self.batches.append(batch)
        return len(batch)

    def close(self) -> None:
        self.closed = True


def _record(indicator: str, year: int) -> GhoRecord:
    return {
        "IndicatorCode": indicator,
        "SpatialDim": "ESP",
        "TimeDim": year,
        "NumericValue": 1.0,
    }


def test_loads_all_indicators_in_batches():
    data = {"A": [_record("A", 2000 + y) for y in range(5)], "B": [_record("B", 2000)]}
    loader = FakeLoader()
    stats = Pipeline(FakeExtractor(data), GhoTransformer(), loader, batch_size=2).run(
        ["A", "B"]
    )
    assert stats.records_read == 6
    assert stats.observations_loaded == 6
    assert stats.indicators_ok == ["A", "B"]
    assert stats.indicators_failed == {}
    # Batches never span indicators: A gives 2+2+1, B gives 1.
    assert [len(b) for b in loader.batches] == [2, 2, 1, 1]


def test_failed_indicator_does_not_stop_the_run():
    data = {"B": [_record("B", 2000)]}
    stats = Pipeline(
        FakeExtractor(data, broken=frozenset({"A"})), GhoTransformer(), FakeLoader()
    ).run(["A", "B"])
    assert stats.indicators_ok == ["B"]
    assert list(stats.indicators_failed) == ["A"]
    assert stats.observations_loaded == 1


def test_skipped_records_are_read_but_not_loaded():
    data: dict[str, list[GhoRecord]] = {
        "A": [{"IndicatorCode": "A", "SpatialDim": None, "TimeDim": 2000}]
    }
    stats = Pipeline(FakeExtractor(data), GhoTransformer(), FakeLoader()).run(["A"])
    assert stats.records_read == 1
    assert stats.observations_loaded == 0


def test_since_years_are_passed_per_indicator_and_missing_means_full():
    data = {"A": [_record("A", 2025)], "B": [_record("B", 2000)]}
    extractor = FakeExtractor(data)
    Pipeline(extractor, GhoTransformer(), FakeLoader()).run(["A", "B"], {"A": 2024})
    assert extractor.since == {"A": 2024, "B": None}


def test_since_year_window_counts_current_year_and_previous_ones():
    assert since_year(3, 2026) == 2024
    assert since_year(1, 2026) == 2026


def test_rejected_records_are_counted_by_reason():
    data: dict[str, list[GhoRecord]] = {
        "A": [
            _record("A", 2000),
            {"IndicatorCode": "A", "SpatialDim": "URY", "TimeDim": 1800},
            {"IndicatorCode": "A", "SpatialDim": None, "TimeDim": 2000},
            {"IndicatorCode": "A", "SpatialDim": None, "TimeDim": 2001},
        ]
    }
    stats = Pipeline(FakeExtractor(data), GhoTransformer(), FakeLoader()).run(["A"])
    assert stats.records_read == 4
    assert stats.observations_loaded == 1
    assert stats.rejected == {
        "year out of range": 1,
        "missing indicator or country": 2,
    }
