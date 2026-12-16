import hashlib
import io
import json
from collections.abc import Mapping

import pytest

from src.etl.bronze import BronzeExtractor, BronzeStore
from src.etl.extract import GhoExtractor, GhoRecord
from src.etl.http import UrllibJsonFetcher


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


def test_original_bytes_are_preserved(tmp_path):
    raw = b'{ "value" : [] }\n'

    store = BronzeStore(tmp_path, "test_run")
    path = store.save_page("IND", 0, {"value": []}, raw_body=raw)

    assert path.read_bytes() == raw


def test_manifest_contains_correct_sha256(tmp_path):
    raw = b'{"value": []}'

    store = BronzeStore(tmp_path, "test_run")
    path = store.save_page("IND", 0, {"value": []}, raw_body=raw)

    manifest_path = tmp_path / "_manifests" / "IND" / path.name

    metadata = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert metadata["sha256"] == hashlib.sha256(raw).hexdigest()
    assert metadata["size_bytes"] == len(raw)
    assert metadata["original_bytes"] is True


def test_replay_rejects_corrupted_file(tmp_path):
    store = BronzeStore(tmp_path, "test_run")
    path = store.save_page("IND", 0, {"value": []})

    path.write_bytes(b'{"value": [123]}')

    with pytest.raises(ValueError, match="Bronze integrity check failed"):
        list(BronzeExtractor(tmp_path).extract("IND"))


def test_http_response_is_saved_without_modification(tmp_path, monkeypatch):
    raw = b'{ "value" : [] }\n'

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *args, **kwargs: io.BytesIO(raw),
    )

    bronze = BronzeStore(tmp_path, "test_run")

    extractor = GhoExtractor(
        UrllibJsonFetcher(),
        "https://api.test",
        bronze=bronze,
    )

    list(extractor.extract("IND"))

    path = tmp_path / "IND" / "test_run_skip0000000.json"

    assert path.read_bytes() == raw
