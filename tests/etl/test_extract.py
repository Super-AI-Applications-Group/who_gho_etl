from collections.abc import Mapping

import pytest

from src.etl.extract import ExtractError, GhoExtractor, GhoRecord
from src.etl.http import FetchError


class FakeFetcher:
    """Serves rows from a list, honouring $top and $skip like the GHO API."""

    def __init__(self, rows: list[GhoRecord]) -> None:
        self.rows = rows
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get_json(self, url: str, params: Mapping[str, str]) -> object:
        self.calls.append((url, dict(params)))
        top, skip = int(params["$top"]), int(params["$skip"])
        return {"value": self.rows[skip : skip + top]}


class FailingFetcher:
    def get_json(self, url: str, params: Mapping[str, str]) -> object:
        raise FetchError("HTTP 404")


def test_pages_until_a_short_page():
    rows: list[GhoRecord] = [{"SpatialDim": f"C{i}", "TimeDim": 2000} for i in range(5)]
    fetcher = FakeFetcher(rows)
    extracted = list(
        GhoExtractor(fetcher, "https://api.test/", page_size=2).extract("IND")
    )
    assert extracted == rows
    assert [call[1]["$skip"] for call in fetcher.calls] == ["0", "2", "4"]
    assert all(call[0] == "https://api.test/IND" for call in fetcher.calls)


def test_exact_multiple_of_page_size_makes_one_extra_request():
    rows: list[GhoRecord] = [{"SpatialDim": "A", "TimeDim": 2000}] * 4
    fetcher = FakeFetcher(rows)
    assert (
        len(list(GhoExtractor(fetcher, "https://api.test", page_size=2).extract("IND")))
        == 4
    )
    assert len(fetcher.calls) == 3


def test_fetch_failure_becomes_extract_error():
    with pytest.raises(ExtractError, match="IND"):
        list(GhoExtractor(FailingFetcher(), "https://api.test").extract("IND"))


def test_unexpected_payload_shape_is_rejected():
    class BadShape:
        def get_json(self, url: str, params: Mapping[str, str]) -> object:
            return {"error": "nope"}

    with pytest.raises(ExtractError, match="unexpected response shape"):
        list(GhoExtractor(BadShape(), "https://api.test").extract("IND"))


def test_page_size_must_be_positive():
    with pytest.raises(ValueError):
        GhoExtractor(FakeFetcher([]), "https://api.test", page_size=0)


def test_since_year_adds_timedim_filter_on_every_page():
    rows: list[GhoRecord] = [{"SpatialDim": "A", "TimeDim": 2025}] * 3
    fetcher = FakeFetcher(rows)
    list(GhoExtractor(fetcher, "https://api.test", page_size=2).extract("IND", 2024))
    assert [call[1]["$filter"] for call in fetcher.calls] == ["TimeDim ge 2024"] * 2


def test_without_since_year_there_is_no_filter():
    fetcher = FakeFetcher([])
    list(GhoExtractor(fetcher, "https://api.test").extract("IND"))
    assert all("$filter" not in call[1] for call in fetcher.calls)
