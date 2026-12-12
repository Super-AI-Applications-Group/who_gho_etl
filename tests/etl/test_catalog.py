from pathlib import Path

import pytest

from src.etl.catalog import CatalogError, load_catalog


def test_loads_each_disease_into_its_indicator_codes(tmp_path: Path):
    path = tmp_path / "diseases.toml"
    path.write_text(
        '[diseases.hiv]\nindicators = ["HIV_1", "HIV_2"]\n\n[diseases.malaria]\nindicators = ["M_1"]\n',
        encoding="utf-8",
    )
    assert load_catalog(path) == {"hiv": ("HIV_1", "HIV_2"), "malaria": ("M_1",)}


def test_rejects_missing_diseases_table(tmp_path: Path):
    path = tmp_path / "diseases.toml"
    path.write_text("[other]\nx = 1\n", encoding="utf-8")
    with pytest.raises(CatalogError):
        load_catalog(path)


def test_rejects_disease_without_indicator_list(tmp_path: Path):
    path = tmp_path / "diseases.toml"
    path.write_text('[diseases.hiv]\nindicators = "HIV_1"\n', encoding="utf-8")
    with pytest.raises(CatalogError, match="diseases.hiv"):
        load_catalog(path)


def test_shipped_catalog_is_valid():
    catalog = load_catalog(Path("config/diseases.toml"))
    assert set(catalog) == {
        "hiv",
        "malaria",
        "tuberculosis",
        "cholera",
        "hepatitis",
        "leprosy",
        "vaccine_coverage",
    }
    assert all(catalog.values())
