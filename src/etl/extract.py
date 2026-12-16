"""Extract raw records from a source. Each source implements ``Extractor``."""

from collections.abc import Iterator
from typing import TYPE_CHECKING, Protocol, TypedDict, cast

from src.etl.http import FetchError, JsonFetcher

if TYPE_CHECKING:  # bronze imports GhoRecord from here; avoid a runtime cycle
    from src.etl.bronze import BronzeStore


class ExtractError(RuntimeError):
    """Raised when a source cannot produce records for an indicator."""


class GhoRecord(TypedDict, total=False):
    """Fields of one row returned by the WHO GHO OData API that we use."""

    IndicatorCode: str
    SpatialDim: str | None
    SpatialDimType: str | None
    TimeDim: int | None
    Dim1: str | None
    Dim1Type: str | None
    Dim2: str | None
    Dim2Type: str | None
    Dim3: str | None
    Dim3Type: str | None
    DataSourceDim: str | None
    NumericValue: float | None
    Value: str | None
    Low: float | None
    High: float | None
    Comments: str | None
    Date: str | None


class Extractor(Protocol):
    def extract(
        self, indicator: str, since_year: int | None = None
    ) -> Iterator[GhoRecord]: ...


class GhoExtractor:
    """Reads every row of an indicator from the GHO OData API, page by page."""

    def __init__(
        self,
        fetcher: JsonFetcher,
        base_url: str,
        page_size: int = 500,
        bronze: "BronzeStore | None" = None,
    ) -> None:
        if page_size < 1:
            raise ValueError("page_size must be at least 1")
        self._fetcher = fetcher
        self._base_url = base_url.rstrip("/")
        self._page_size = page_size
        self._bronze = bronze

    def extract(
        self, indicator: str, since_year: int | None = None
    ) -> Iterator[GhoRecord]:
        """Yield rows of ``indicator``; with ``since_year`` only rows from that year on."""
        skip = 0
        while True:
            rows = self._fetch_page(indicator, skip, since_year)
            yield from rows
            if len(rows) < self._page_size:
                return
            skip += self._page_size

    def _fetch_page(
        self, indicator: str, skip: int, since_year: int | None
    ) -> list[GhoRecord]:
        params = {"$top": str(self._page_size), "$skip": str(skip)}
        # TimeDim is the only filter GHO supports for update windows; Date does not work.
        if since_year is not None:
            params["$filter"] = f"TimeDim ge {since_year}"
        try:
            payload = self._fetcher.get_json(f"{self._base_url}/{indicator}", params)
        except FetchError as exc:
            raise ExtractError(f"{indicator}: {exc}") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("value"), list):
            raise ExtractError(f"{indicator}: unexpected response shape")
        if self._bronze is not None:
            self._bronze.save_page(
                indicator,
                skip,
                payload,
                raw_body=getattr(self._fetcher, "last_raw_body", None),
            )
        return cast(list[GhoRecord], payload["value"])
