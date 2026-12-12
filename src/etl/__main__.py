"""Command-line entry point: ``python -m src.etl [disease ...]``.

With no arguments every disease in the catalog is processed.
If ``ETL_INTERVAL_HOURS`` is a positive number, the run repeats every that many
hours (see ``src.etl.schedule``). Otherwise it runs once and exits.
"""

import sys
from collections.abc import Sequence

from src.etl.catalog import load_catalog
from src.etl.config import Settings
from src.etl.extract import GhoExtractor
from src.etl.http import UrllibJsonFetcher
from src.etl.load import PostgresLoader
from src.etl.pipeline import Pipeline
from src.etl.schedule import run_every
from src.etl.transform import GhoTransformer


def run_etl(settings: Settings, diseases: Sequence[str]) -> int:
    """One pass over ``diseases``. Returns 1 if any indicator failed, else 0."""
    catalog = load_catalog(settings.catalog_path)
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

    if settings.interval_hours is None:
        return run_etl(settings, diseases)

    print(f"scheduled: every {settings.interval_hours:g} hour(s)")
    run_every(lambda: run_etl(settings, diseases), settings.interval_hours)
    return 0  # unreachable in practice: the schedule loops until the container stops


if __name__ == "__main__":
    raise SystemExit(main())
