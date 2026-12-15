import pytest

import src.etl.__main__ as cli
from src.etl.__main__ import main
from src.etl.config import Settings
from src.etl.extract import ExtractError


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


@pytest.mark.parametrize(
    ("argv", "interval", "expected"),
    [
        (["--full"], "0", True),  # one-off run
        (["--full"], "12", True),  # scheduled run
        ([], "0", False),
    ],
)
def test_full_flag_reaches_run_etl(monkeypatch, argv, interval, expected):
    import src.etl.__main__ as cli

    calls = []
    monkeypatch.setenv("ETL_INTERVAL_HOURS", interval)
    monkeypatch.setattr(
        cli,
        "run_etl",
        lambda *a, full=False, from_bronze=False: calls.append(full) or 0,
    )
    monkeypatch.setattr(cli, "run_every", lambda fn, hours, **kw: fn())
    main(argv)
    assert calls == [expected]


def test_from_bronze_flag_reaches_run_etl(monkeypatch):
    import src.etl.__main__ as cli

    seen = {}

    def fake_run_etl(*a, full=False, from_bronze=False):
        seen.update(full=full, from_bronze=from_bronze)
        return 0

    monkeypatch.setenv("ETL_INTERVAL_HOURS", "0")
    monkeypatch.setattr(cli, "run_etl", fake_run_etl)
    assert main(["--from-bronze"]) == 0
    assert seen == {"full": False, "from_bronze": True}


def test_reference_failure_does_not_stop_the_other_table(monkeypatch, capsys):
    class FakeLoader:
        def close(self) -> None:
            pass

    def countries_down(source, loader):
        raise ExtractError("countries down")

    refreshed = []

    def indicators_ok(source, loader):
        refreshed.append("indicators")
        return 3

    monkeypatch.setattr(cli, "GhoReferenceSource", lambda fetcher, base: object())
    monkeypatch.setattr(cli, "PostgresReferenceLoader", lambda url: FakeLoader())
    monkeypatch.setattr(cli, "refresh_countries", countries_down)
    monkeypatch.setattr(cli, "refresh_indicators", indicators_ok)
    monkeypatch.setattr(cli, "refresh_population", lambda source, loader: 0)
    cli.refresh_references(Settings.from_env())
    assert refreshed == ["indicators"]
    assert "FAILED reference countries: countries down" in capsys.readouterr().err
