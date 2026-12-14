import json
from collections.abc import Mapping

from src.etl.bronze import BronzeExtractor, BronzeStore
from src.etl.extract import GhoExtractor, GhoRecord


class FakeFetcher:
    def __init__(self, rows: list[GhoRecord]) -> None:
        self.rows = rows

    def get_json(self, url: str, params: Mapping[str, str]) -> object:
        top, skip = int(params["$top"]), int(params["$skip"])
        return {"value": self.rows[skip : skip + top]}


def test_every_page_is_saved_with_run_id_and_skip(tmp_path):
    rows: list[GhoRecord] = [{"SpatialDim": f"C{i}", "TimeDim": 2000} for i in range(5)]
    bronze = BronzeStore(tmp_path, "20261214T090000Z")
    list(GhoExtractor(FakeFetcher(rows), "https://api.test", 2, bronze).extract("IND"))

    files = sorted(p.name for p in (tmp_path / "IND").iterdir())
    assert files == [
        "20261214T090000Z_skip0000000.json",
        "20261214T090000Z_skip0000002.json",
        "20261214T090000Z_skip0000004.json",
    ]
    saved = json.loads((tmp_path / "IND" / files[0]).read_text(encoding="utf-8"))
    assert saved == {"value": rows[0:2]}


def test_replay_returns_all_runs_oldest_first(tmp_path):
    old = [{"SpatialDim": "OLD", "TimeDim": 2000}]
    new = [{"SpatialDim": "NEW", "TimeDim": 2026}]
    BronzeStore(tmp_path, "20261201T000000Z").save_page("IND", 0, {"value": old})
    BronzeStore(tmp_path, "20261214T000000Z").save_page("IND", 0, {"value": new})

    replayed = list(BronzeExtractor(tmp_path).extract("IND", since_year=2026))
    assert replayed == old + new  # since_year is ignored on replay


def test_missing_indicator_replays_nothing(tmp_path):
    assert list(BronzeExtractor(tmp_path).extract("NOPE")) == []
