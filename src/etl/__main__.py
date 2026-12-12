"""Command-line entry point: ``python -m src.etl [disease ...]``.

With no arguments every disease in the catalog is processed.
"""

import sys
from collections.abc import Sequence

from src.etl.catalog import load_catalog
from src.etl.config import Settings
from src.etl.extract import GhoExtractor
from src.etl.http import UrllibJsonFetcher
from src.etl.load import PostgresLoader
from src.etl.pipeline import Pipeline
from src.etl.transform import GhoTransformer


def main(argv: Sequence[str] | None = None) -> int:
    settings = Settings.from_env()
    catalog = load_catalog(settings.catalog_path)

    diseases = list(argv if argv is not None else sys.argv[1:]) or list(catalog)
    unknown = [d for d in diseases if d not in catalog]
    if unknown:
        print(
            f"unknown disease(s): {', '.join(unknown)}; known: {', '.join(catalog)}",
            file=sys.stderr,
        )
        return 2

    indicators = list(dict.fromkeys(code for d in diseases for code in catalog[d]))

    loader = PostgresLoader(settings.database_url)
    try:
        pipeline = Pipeline(
            extractor=GhoExtractor(
                UrllibJsonFetcher(), settings.base_url, settings.page_size
            ),
            transformer=GhoTransformer(),
            loader=loader,
        )
        stats = pipeline.run(indicators)
    finally:
        loader.close()

    print(
        f"records read: {stats.records_read}, observations loaded: {stats.observations_loaded}, "
        f"indicators ok: {len(stats.indicators_ok)}, failed: {len(stats.indicators_failed)}"
    )
    for indicator, reason in stats.indicators_failed.items():
        print(f"FAILED {indicator}: {reason}", file=sys.stderr)
    return 1 if stats.indicators_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
