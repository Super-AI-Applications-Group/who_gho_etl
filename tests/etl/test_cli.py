import pytest

from src.etl.__main__ import main


@pytest.fixture(autouse=True)
def _database_url(monkeypatch):
    # Settings need a URL, but these tests never connect to it.
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/none")


def test_unknown_disease_exits_with_2(capsys):
    assert main(["not-a-disease"]) == 2
    assert "unknown disease(s): not-a-disease" in capsys.readouterr().err


def test_unknown_reference_table_is_rejected_by_argparse():
    with pytest.raises(SystemExit) as exc:
        main(["--refresh-reference", "planets"])
    assert exc.value.code == 2
