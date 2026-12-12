"""Command-line entry point.

    python -m src.etl [disease ...]                       load observations
    python -m src.etl --refresh-reference countries       load a reference table

With no disease arguments every disease in the catalog is processed.
If ``ETL_INTERVAL_HOURS`` is a positive number, the observations run repeats
every that many hours (see ``src.etl.schedule``). Otherwise it runs once.
"""

import argparse
import sys
from collections.abc import Sequence

from src.etl.catalog import load_catalog
from src.etl.config import Settings
from src.etl.extract import ExtractError, GhoExtractor
from src.etl.http import UrllibJsonFetcher
from src.etl.load import PostgresLoader, PostgresReferenceLoader
from src.etl.pipeline import Pipeline
from src.etl.reference import (
    GhoReferenceSource,
    refresh_countries,
    refresh_indicators,
)
from src.etl.schedule import run_every
from src.etl.transform import GhoTransformer

REFERENCE_TABLES = ("countries", "indicators")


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


def refresh_reference(settings: Settings, table: str) -> int:
    """Refresh one reference table. Returns 1 if the source failed, else 0."""
    source = GhoReferenceSource(UrllibJsonFetcher(), settings.base_url)
    loader = PostgresReferenceLoader(settings.database_url)
    try:
        if table == "countries":
            written = refresh_countries(source, loader)
        elif table == "indicators":
            written = refresh_indicators(source, loader)
        else:  # argparse limits the choices, so this is only a guard
            raise ValueError(f"unknown reference table: {table}")
    except ExtractError as exc:
        print(f"FAILED {table}: {exc}", file=sys.stderr)
        return 1
    finally:
        loader.close()
    print(f"{table}: {written} rows upserted")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.etl")
    parser.add_argument(
        "diseases", nargs="*", help="disease names from the catalog (default: all)"
    )
    parser.add_argument(
        "--refresh-reference",
        choices=REFERENCE_TABLES,
        help="load a reference table instead of observations",
    )
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    if args.refresh_reference:
        return refresh_reference(settings, args.refresh_reference)

    catalog = load_catalog(settings.catalog_path)
    diseases = list(args.diseases) or list(catalog)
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
