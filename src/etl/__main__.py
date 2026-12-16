"""Command-line entry point.

    python -m src.etl [--full] [--from-bronze] [disease ...]   load observations
    python -m src.etl --refresh-reference countries       load a reference table

With no disease arguments every disease in the catalog is processed.
If ``ETL_INTERVAL_HOURS`` is a positive number, the observations run repeats
every that many hours (see ``src.etl.schedule``). Otherwise it runs once.
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

from src.etl.bronze import BronzeExtractor, BronzeStore
from src.etl.catalog import load_catalog
from src.etl.config import Settings
from src.etl.extract import ExtractError, GhoExtractor
from src.etl.gold import refresh_gold
from src.etl.http import UrllibJsonFetcher
from src.etl.load import PostgresLoader, PostgresReferenceLoader
from src.etl.pipeline import Pipeline, since_year
from src.etl.reference import (
    GhoReferenceSource,
    refresh_countries,
    refresh_indicators,
)
from src.etl.schedule import run_every
from src.etl.transform import GhoTransformer
from src.etl.worldbank import WorldBankSource, refresh_population

REFERENCE_TABLES = ("countries", "indicators", "population")


def run_etl(
    settings: Settings,
    diseases: Sequence[str],
    *,
    full: bool = False,
    from_bronze: bool = False,
) -> int:
    """One pass over ``diseases``. Returns 1 if any indicator failed, else 0.

    Indicators that loaded in an earlier run only re-fetch the refresh window
    (``ETL_REFRESH_YEARS``). New indicators, or every indicator with ``full``, load completely.
    With ``from_bronze`` nothing is fetched: saved raw pages are replayed (always complete).
    """
    catalog = load_catalog(settings.catalog_path)
    indicators = list(dict.fromkeys(code for d in diseases for code in catalog[d]))
    if not from_bronze:
        try:
            refresh_references(settings)
        except ExtractError as exc:
            print(str(exc), file=sys.stderr)
            return 1

    loader = PostgresLoader(settings.database_url)
    try:
        if from_bronze:
            full = True
        loaded = set() if full else loader.loaded_indicators()
        window_start = since_year(settings.refresh_years, datetime.now(UTC).year)
        since = {code: window_start for code in indicators if code in loaded}

        started = datetime.now(UTC)
        if from_bronze:
            extractor = BronzeExtractor(settings.bronze_dir)
        else:
            run_id = started.strftime("%Y%m%dT%H%M%SZ")
            extractor = GhoExtractor(
                UrllibJsonFetcher(),
                settings.base_url,
                settings.page_size,
                bronze=BronzeStore(settings.bronze_dir, run_id),
            )
        pipeline = Pipeline(
            extractor=extractor,
            transformer=GhoTransformer(),
            loader=loader,
        )
        stats = pipeline.run(indicators, since)
        status = "partial" if stats.indicators_failed else "ok"
        loader.record_run(started, datetime.now(UTC), status, stats.indicators_ok)
        if not stats.indicators_failed:
            refresh_gold(settings.database_url)
    finally:
        loader.close()

    print(
        f"records read: {stats.records_read}, observations loaded: {stats.observations_loaded}, "
        f"indicators ok: {len(stats.indicators_ok)}, failed: {len(stats.indicators_failed)}, "
        f"incremental: {len(since)}, full: {len(indicators) - len(since)}"
    )
    for reason, count in stats.rejected.items():
        print(f"rejected {count}: {reason}")
    for indicator, reason in stats.indicators_failed.items():
        print(f"FAILED {indicator}: {reason}", file=sys.stderr)
    return 1 if stats.indicators_failed else 0


def refresh_references(settings: Settings) -> None:
    """Refresh countries, indicators and population before loading observations.

    Raise ExtractError immediately if any reference source fails.
    """
    source = GhoReferenceSource(UrllibJsonFetcher(), settings.base_url)
    worldbank = WorldBankSource(
        UrllibJsonFetcher(),
        bronze=BronzeStore(
            settings.bronze_dir, datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        ),
    )
    loader = PostgresReferenceLoader(settings.database_url)
    try:
        for table, refresh in (
            ("countries", lambda: refresh_countries(source, loader)),
            ("indicators", lambda: refresh_indicators(source, loader)),
            ("population", lambda: refresh_population(worldbank, loader)),
        ):
            try:
                refresh()
            except ExtractError as exc:
                raise ExtractError(f"FAILED reference {table}: {exc}") from exc
    finally:
        loader.close()


def refresh_reference(settings: Settings, table: str) -> int:
    """Refresh one reference table. Returns 1 if the source failed, else 0."""
    source = GhoReferenceSource(UrllibJsonFetcher(), settings.base_url)
    loader = PostgresReferenceLoader(settings.database_url)
    try:
        if table == "countries":
            written = refresh_countries(source, loader)
        elif table == "indicators":
            written = refresh_indicators(source, loader)
        elif table == "population":
            worldbank = WorldBankSource(
                UrllibJsonFetcher(),
                bronze=BronzeStore(
                    settings.bronze_dir, datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                ),
            )
            written = refresh_population(worldbank, loader)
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
        "--full",
        action="store_true",
        help="reload every year of every indicator instead of the refresh window",
    )
    parser.add_argument(
        "--from-bronze",
        action="store_true",
        help="rebuild observations from saved raw pages instead of calling the API",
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
        return run_etl(settings, diseases, full=args.full, from_bronze=args.from_bronze)

    print(f"scheduled: every {settings.interval_hours:g} hour(s)")
    run_every(
        lambda: run_etl(
            settings, diseases, full=args.full, from_bronze=args.from_bronze
        ),
        settings.interval_hours,
    )
    return 0  # unreachable in practice: the schedule loops until the container stops


if __name__ == "__main__":
    raise SystemExit(main())
