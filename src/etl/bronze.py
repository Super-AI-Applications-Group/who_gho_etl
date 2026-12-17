"""Bronze layer: raw GHO pages, saved as they were received and never edited.

Each page lands in ``<root>/<indicator>/<run_id>_skip<N>.json``. ``run_id`` is
the UTC start time of the run, so the file name carries the extraction date.
Replaying the files (``BronzeExtractor``) rebuilds silver and gold without
calling the API.
"""

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import cast

from src.etl.extract import GhoRecord


class BronzeStore:
    """Writes the pages of one run."""

    def __init__(self, root: Path, run_id: str) -> None:
        self._root = root
        self._run_id = run_id

    def save_page(
        self,
        indicator: str,
        skip: int,
        payload: object,
        raw_body: bytes | None = None,
    ) -> Path:
        folder = self._root / indicator
        folder.mkdir(parents=True, exist_ok=True)

        path = folder / f"{self._run_id}_skip{skip:07d}.json"

        content = (
            raw_body
            if raw_body is not None
            else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        )

        path.write_bytes(content)

        metadata = {
            "indicator": indicator,
            "run_id": self._run_id,
            "offset": skip,
            "file": path.name,
            "size_bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "original_bytes": raw_body is not None,
        }

        manifest_dir = self._root / "_manifests" / indicator
        manifest_dir.mkdir(parents=True, exist_ok=True)

        manifest_path = manifest_dir / path.name
        manifest_path.write_text(
            json.dumps(metadata, indent=2),
            encoding="utf-8",
        )

        return path


class BronzeExtractor:
    """Replays saved pages, oldest run first, so newer rows overwrite older ones on load.

    ``since_year`` is ignored: a replay always covers every saved page.
    """

    def __init__(self, root: Path) -> None:
        self._root = root

    def extract(
        self, indicator: str, since_year: int | None = None
    ) -> Iterator[GhoRecord]:
        folder = self._root / indicator
        if not folder.is_dir():
            return
        # Names start with the run id (a UTC timestamp), so sorting is chronological.
        for path in sorted(folder.glob("*.json")):
            content = path.read_bytes()

            manifest_path = self._root / "_manifests" / indicator / path.name

            if manifest_path.exists():
                metadata = json.loads(manifest_path.read_text(encoding="utf-8"))

                actual_hash = hashlib.sha256(content).hexdigest()

                if actual_hash != metadata["sha256"]:
                    raise ValueError(f"Bronze integrity check failed: {path}")

            payload = json.loads(content)
            yield from cast(list[GhoRecord], payload["value"])
