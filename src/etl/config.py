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
        )
