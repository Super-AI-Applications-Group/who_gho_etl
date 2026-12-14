"""Turn raw source records into domain objects. Each source implements ``Transformer``."""

import math
from datetime import datetime
from typing import Protocol, cast

from src.etl.domain import Observation
from src.etl.extract import GhoRecord

MIN_YEAR = 1900
MAX_YEAR = 2100


class RejectedRecord(ValueError):
    """A record that cannot become an observation. ``reason`` is counted in the run summary."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Transformer(Protocol):
    def transform(self, record: GhoRecord) -> Observation:
        """Return the observation. Raise ``RejectedRecord`` if the record is unusable."""
        ...


class GhoTransformer:
    """Maps GHO rows to ``Observation`` and checks them.

    Rejected (counted by reason, not loaded): missing indicator, country or year;
    a year that is not a whole number or is outside 1900-2100; a number that is
    not a number; a lower bound above the upper bound.

    Kept but cleaned: text is trimmed and empty text becomes ``None``; a number
    that is infinite or NaN becomes ``None``; the original ``Value`` text is
    kept because it can carry ranges such as ``"580 [<500 - 660]"``. Provenance
    fields that cannot be parsed (for example a bad ``Date``) become ``None``
    and do not reject the row.
    """

    def transform(self, record: GhoRecord) -> Observation:
        indicator = _text(record.get("IndicatorCode"))
        country = _text(record.get("SpatialDim"))
        if indicator is None or country is None:
            raise RejectedRecord("missing indicator or country")
        numeric = _number(record.get("NumericValue"))
        low = _number(record.get("Low"))
        high = _number(record.get("High"))
        if low is not None and high is not None and low > high:
            raise RejectedRecord("low above high")
        return Observation(
            indicator_code=indicator,
            country_code=country,
            year=_year(record.get("TimeDim")),
            dimension=_join(
                _text(record.get("Dim1")),
                _text(record.get("Dim2")),
                _text(record.get("Dim3")),
            ),
            numeric_value=numeric,
            value_text=_text(record.get("Value")),
            low=low,
            high=high,
            dimension_type=_join(
                _text(record.get("Dim1Type")),
                _text(record.get("Dim2Type")),
                _text(record.get("Dim3Type")),
            )
            or None,
            spatial_type=_text(record.get("SpatialDimType")),
            data_source=_text(record.get("DataSourceDim")),
            comments=_text(record.get("Comments")),
            source_updated=_optional_datetime(record.get("Date")),
        )


def _text(value: str | None) -> str | None:
    """Trimmed text, or ``None`` when empty."""
    if value is None:
        return None
    stripped = str(value).strip()
    return stripped or None


def _join(*values: str | None) -> str:
    """Non-empty values in order, joined with ``/``."""
    return "/".join(v for v in values if v)


def _year(value: object) -> int:
    if value is None:
        raise RejectedRecord("missing year")
    try:
        year = int(cast(int | str, value))
    except (TypeError, ValueError):
        raise RejectedRecord("invalid year") from None
    if not MIN_YEAR <= year <= MAX_YEAR:
        raise RejectedRecord("year out of range")
    return year


def _number(value: object) -> float | None:
    if value is None:
        return None
    try:
        number = float(cast(float | str, value))
    except (TypeError, ValueError):
        raise RejectedRecord("invalid number") from None
    return number if math.isfinite(number) else None


def _optional_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None
