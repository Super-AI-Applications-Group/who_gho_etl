import pytest

from src.etl.domain import Country, Indicator
from src.etl.extract import ExtractError
from src.etl.http import FetchError
from src.etl.reference import GhoReferenceSource, refresh_countries, refresh_indicators

BASE = "https://example.test/api"


class FakeFetcher:
    def __init__(self, payload=None, error: Exception | None = None) -> None:
        self.payload = payload
        self.error = error
        self.calls: list[str] = []

    def get_json(self, url, params):
        self.calls.append(url)
        if self.error:
            raise self.error
        return self.payload


class FakeLoader:
    def __init__(self) -> None:
        self.saved: list[Country] = []

    def save_countries(self, countries):
        self.saved = list(countries)
        return len(self.saved)

    def close(self) -> None:
        pass


def test_countries_are_mapped_with_region():
    payload = {
        "value": [
            {
                "Code": "ABW",
                "Title": "Aruba",
                "ParentCode": "AMR",
                "ParentTitle": "Americas",
            },
            {
                "Code": "AFG",
                "Title": "Afghanistan",
                "ParentCode": "EMR",
                "ParentTitle": "Eastern Mediterranean",
            },
        ]
    }
    fetcher = FakeFetcher(payload)
    countries = GhoReferenceSource(fetcher, BASE + "/").countries()
    assert fetcher.calls == [BASE + "/DIMENSION/COUNTRY/DimensionValues"]
    assert countries[0] == Country("ABW", "Aruba", "AMR", "Americas")
    assert len(countries) == 2


def test_rows_without_code_are_skipped_and_missing_title_falls_back_to_code():
    payload = {"value": [{"Title": "No code"}, {"Code": "XYZ"}]}
    countries = GhoReferenceSource(FakeFetcher(payload), BASE).countries()
    assert countries == [Country("XYZ", "XYZ", None, None)]


def test_fetch_failure_becomes_extract_error():
    source = GhoReferenceSource(FakeFetcher(error=FetchError("HTTP 502")), BASE)
    with pytest.raises(ExtractError, match="502"):
        source.countries()


def test_unexpected_shape_becomes_extract_error():
    with pytest.raises(ExtractError, match="unexpected response shape"):
        GhoReferenceSource(FakeFetcher({"nope": 1}), BASE).countries()


def test_refresh_countries_writes_every_country():
    payload = {"value": [{"Code": "URY", "Title": "Uruguay"}]}
    loader = FakeLoader()
    written = refresh_countries(GhoReferenceSource(FakeFetcher(payload), BASE), loader)
    assert written == 1
    assert loader.saved == [Country("URY", "Uruguay", None, None)]


class FakeIndicatorLoader:
    def __init__(self) -> None:
        self.saved: list[Indicator] = []

    def save_indicators(self, indicators):
        self.saved = list(indicators)
        return len(self.saved)


def test_indicators_are_mapped_and_archived_flag_comes_from_name():
    payload = {
        "value": [
            {
                "IndicatorCode": "HIV_0000000026",
                "IndicatorName": "Number of new HIV infections",
                "Language": "EN",
            },
            {
                "IndicatorCode": "Adult_curr_cig_smoking",
                "IndicatorName": "Archived, see TOBACCO_INDICATOR",
                "Language": "EN",
            },
        ]
    }
    indicators = GhoReferenceSource(FakeFetcher(payload), BASE).indicators()
    assert indicators == [
        Indicator("HIV_0000000026", "Number of new HIV infections", "EN", False),
        Indicator(
            "Adult_curr_cig_smoking", "Archived, see TOBACCO_INDICATOR", "EN", True
        ),
    ]


def test_indicator_rows_without_code_are_skipped():
    payload = {"value": [{"IndicatorName": "no code"}, {"IndicatorCode": "X1"}]}
    indicators = GhoReferenceSource(FakeFetcher(payload), BASE).indicators()
    assert indicators == [Indicator("X1", "X1", None, False)]


def test_refresh_indicators_writes_every_indicator():
    payload = {
        "value": [
            {
                "IndicatorCode": "MALARIA_EST_CASES",
                "IndicatorName": "Cases",
                "Language": "EN",
            }
        ]
    }
    loader = FakeIndicatorLoader()
    assert (
        refresh_indicators(GhoReferenceSource(FakeFetcher(payload), BASE), loader) == 1
    )
    assert loader.saved == [Indicator("MALARIA_EST_CASES", "Cases", "EN", False)]
