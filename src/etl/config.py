"""Runtime settings, read from environment variables with safe defaults."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BASE_URL = "https://ghoapi.azureedge.net/api"


class ConfigError(ValueError):
    """Raised when a required setting is missing."""


@dataclass(frozen=True, slots=True)
class Settings:
    base_url: str
    database_url: str
    catalog_path: Path
    page_size: int
    refresh_years: int  # incremental runs re-fetch this many recent years
    interval_hours: float | None  # None: run once and exit
    bronze_dir: Path = Path("data/bronze")  # raw pages, see src/etl/bronze.py

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        values = os.environ if env is None else env
        database_url = values.get("DATABASE_URL", "")
        if not database_url:
            raise ConfigError("DATABASE_URL is not set (see .env.example)")
        return cls(
            base_url=values.get("GHO_BASE_URL", DEFAULT_BASE_URL).rstrip("/"),
            database_url=database_url,
            catalog_path=Path(values.get("ETL_CATALOG_PATH", "config/diseases.toml")),
            page_size=int(values.get("ETL_PAGE_SIZE", "500")),
            refresh_years=_parse_refresh_years(values.get("ETL_REFRESH_YEARS", "3")),
            interval_hours=_parse_interval(values.get("ETL_INTERVAL_HOURS", "")),
            bronze_dir=Path(values.get("ETL_BRONZE_DIR", "data/bronze")),
        )


def _parse_refresh_years(raw: str) -> int:
    try:
        years = int(raw.strip())
    except ValueError as exc:
        raise ConfigError(
            f"ETL_REFRESH_YEARS must be a whole number, got {raw!r}"
        ) from exc
    if years < 1:
        raise ConfigError(f"ETL_REFRESH_YEARS must be at least 1, got {raw!r}")
    return years


def _parse_interval(raw: str) -> float | None:
    """Empty or 0 means a single run; a positive number repeats every N hours."""
    raw = raw.strip()
    if not raw:
        return None
    try:
        hours = float(raw)
    except ValueError as exc:
        raise ConfigError(f"ETL_INTERVAL_HOURS must be a number, got {raw!r}") from exc
    if hours < 0:
        raise ConfigError(f"ETL_INTERVAL_HOURS must not be negative, got {raw!r}")
    return hours or None
