import pytest

from src.etl.config import ConfigError, Settings


def test_database_url_is_required():
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        Settings.from_env({})


def test_defaults_and_overrides():
    settings = Settings.from_env(
        {"DATABASE_URL": "postgresql://u:p@h/db", "GHO_BASE_URL": "https://x/api/"}
    )
    assert settings.database_url == "postgresql://u:p@h/db"
    assert settings.base_url == "https://x/api"
    assert settings.page_size == 500


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("", None), ("0", None), ("12", 12.0), ("0.5", 0.5), (" 6 ", 6.0)],
)
def test_interval_hours(raw, expected):
    settings = Settings.from_env(
        {"DATABASE_URL": "postgresql://u:p@h/db", "ETL_INTERVAL_HOURS": raw}
    )
    assert settings.interval_hours == expected


@pytest.mark.parametrize("raw", ["soon", "-1"])
def test_interval_hours_rejects_bad_values(raw):
    with pytest.raises(ConfigError, match="ETL_INTERVAL_HOURS"):
        Settings.from_env(
            {"DATABASE_URL": "postgresql://u:p@h/db", "ETL_INTERVAL_HOURS": raw}
        )


def test_refresh_years_defaults_to_three_and_must_be_positive():
    base = {"DATABASE_URL": "postgresql://u:p@h/db"}
    assert Settings.from_env(base).refresh_years == 3
    assert Settings.from_env({**base, "ETL_REFRESH_YEARS": "5"}).refresh_years == 5
    with pytest.raises(ConfigError, match="at least 1"):
        Settings.from_env({**base, "ETL_REFRESH_YEARS": "0"})
    with pytest.raises(ConfigError, match="whole number"):
        Settings.from_env({**base, "ETL_REFRESH_YEARS": "three"})
