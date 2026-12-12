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
