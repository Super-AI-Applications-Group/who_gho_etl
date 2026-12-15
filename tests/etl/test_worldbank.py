import pytest

from src.etl.domain import Population
from src.etl.extract import ExtractError
from src.etl.http import FetchError
from src.etl.worldbank import WorldBankSource

BASE = "https://example.test/v2"


class FakeFetcher:
    def __init__(self, payload=None, error: Exception | None = None) -> None:
        self.payload = payload
        self.error = error
        self.calls: list[tuple[str, dict]] = []

    def get_json(self, url, params):
        self.calls.append((url, dict(params)))
        if self.error:
            raise self.error
        return self.payload


def test_rows_map_to_population_and_skip_nulls():
    payload = [
        {"page": 1, "pages": 1},
        [
            {"countryiso3code": "URY", "date": "2020", "value": 3461734},
            {"countryiso3code": "URY", "date": "2021", "value": None},  # no value
            {"countryiso3code": "", "date": "2020", "value": 5},  # no code
            {
                "countryiso3code": "WLD",
                "date": "2020",
                "value": 7.8e9,
            },  # aggregate kept
        ],
    ]
    fetcher = FakeFetcher(payload)
    rows = WorldBankSource(fetcher, BASE).population()
    assert rows == [
        Population("URY", 2020, 3461734.0),
        Population("WLD", 2020, 7.8e9),
    ]
    url, params = fetcher.calls[0]
    assert url == BASE + "/country/all/indicator/SP.POP.TOTL"
    assert params == {"format": "json", "per_page": "30000"}


def test_fetch_failure_becomes_extract_error():
    source = WorldBankSource(FakeFetcher(error=FetchError("HTTP 503")), BASE)
    with pytest.raises(ExtractError, match="503"):
        source.population()


def test_error_body_is_reported_as_unexpected_shape():
    # The API answers with a list of messages, not [meta, rows], when a request is refused.
    payload = [{"message": [{"id": "120", "value": "Invalid format"}]}]
    with pytest.raises(ExtractError, match="unexpected response shape"):
        WorldBankSource(FakeFetcher(payload), BASE).population()
