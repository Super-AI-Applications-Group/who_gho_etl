"""Core data type shared by every ETL stage."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class Observation:
    """One indicator value for one country and year.

    ``dimension`` holds the breakdown values (for example sex or age group),
    joined with ``/`` when there is more than one, or an empty string when the
    indicator has none. ``dimension_type`` names those breakdowns in the same
    order. The last fields are provenance and are optional.
    """

    indicator_code: str
    country_code: str
    year: int
    dimension: str
    numeric_value: float | None
    value_text: str | None
    low: float | None
    high: float | None
    dimension_type: str | None = None
    spatial_type: str | None = None  # COUNTRY, REGION, GLOBAL, ...
    data_source: str | None = None
    comments: str | None = None
    source_updated: datetime | None = None


@dataclass(frozen=True, slots=True)
class Country:
    """One row of the GHO country dimension, with its WHO region."""

    code: str
    name: str
    region_code: str | None
    region_name: str | None


@dataclass(frozen=True, slots=True)
class Population:
    """Total population of one country in one year, from the World Bank."""

    country_code: str
    year: int
    population: float


@dataclass(frozen=True, slots=True)
class Indicator:
    """One GHO indicator. Archived ones are kept, flagged, for old data."""

    code: str
    name: str
    language: str | None
    archived: bool
