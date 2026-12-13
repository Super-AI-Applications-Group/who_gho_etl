"""Turn raw source records into domain objects. Each source implements ``Transformer``."""

from datetime import datetime
from typing import Protocol

from src.etl.domain import Observation
from src.etl.extract import GhoRecord


class Transformer(Protocol):
    def transform(self, record: GhoRecord) -> Observation | None:
        """Return the observation, or ``None`` if the record cannot be used."""
        ...


class GhoTransformer:
    """Maps GHO rows to ``Observation``.

    Rows without an indicator, country or year are skipped. A missing numeric
    value is kept as ``None``; the original ``Value`` text is preserved because
    it can carry ranges such as ``"580 [<500 - 660]"``.
    """

    def transform(self, record: GhoRecord) -> Observation | None:
        indicator = record.get("IndicatorCode")
        country = record.get("SpatialDim")
        year = record.get("TimeDim")
        if not indicator or not country or year is None:
            return None
        return Observation(
            indicator_code=indicator,
            country_code=country,
            year=int(year),
            dimension=_join(record.get("Dim1"), record.get("Dim2"), record.get("Dim3")),
            numeric_value=_optional_float(record.get("NumericValue")),
            value_text=record.get("Value"),
            low=_optional_float(record.get("Low")),
            high=_optional_float(record.get("High")),
            dimension_type=_join(
                record.get("Dim1Type"), record.get("Dim2Type"), record.get("Dim3Type")
            )
            or None,
            spatial_type=record.get("SpatialDimType") or None,
            data_source=record.get("DataSourceDim") or None,
            comments=record.get("Comments") or None,
            source_updated=_optional_datetime(record.get("Date")),
        )


def _join(*values: str | None) -> str:
    """Non-empty values in order, joined with ``/``."""
    return "/".join(v for v in values if v)


def _optional_float(value: float | None) -> float | None:
    return None if value is None else float(value)


def _optional_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None
