# who_gho_etl

ETL pipeline that extracts infectious-disease data from the World Health Organization's Global Health Observatory (GHO) OData API, transforms it, and loads it into PostgreSQL.

- **Data sources:** WHO GHO OData API, base URL `https://ghoapi.azureedge.net/api` (see [who.int/data/gho/info/gho-odata-api](https://who.int/data/gho/info/gho-odata-api)), and the World Bank population API, `https://api.worldbank.org/v2` (indicator `SP.POP.TOTL`), used as the denominator for per-100,000 rates.
- **Access:** public. No API key or login.
- **Diseases:** defined in [`config/diseases.toml`](config/diseases.toml). Today: HIV, malaria, tuberculosis, cholera, hepatitis, leprosy and vaccine coverage (DTP, polio, measles).
- **Scheduling:** `docker compose up` runs the ETL every 12 hours (`ETL_INTERVAL_HOURS`). See [Scheduled runs](#scheduled-runs).

## Quick start (Docker)

You need Docker with Compose.

```bash
cp .env.example .env          # then set the passwords: POSTGRES_PASSWORD, GRAFANA_ADMIN_PASSWORD, GRAFANA_DB_PASSWORD
docker compose up --build     # starts PostgreSQL, the ETL, the query API and Grafana; runs the ETL for all diseases
```

The `etl` service then keeps running and repeats the load every `ETL_INTERVAL_HOURS` hours. The other services are on localhost: the [query API](#query-api) on port 8000 and the [Grafana dashboard](#dashboard-grafana) on port 3000. Stop everything with `docker compose down`. Data is kept in the `pgdata` volume, so `docker compose down` does not delete it (`docker compose down -v` does).

To load only some diseases, or to run once without the schedule:

```bash
docker compose run --rm -e ETL_INTERVAL_HOURS=0 etl hiv
docker compose run --rm -e ETL_INTERVAL_HOURS=0 etl hiv malaria
```

## Scheduled runs

The `etl` service repeats the load on a fixed interval, in one long-running container:

- The first run starts right away, then one run every `ETL_INTERVAL_HOURS` (default `12`).
- Each run logs its start, its end and its result, with timestamps:
  ```
  run 2 started at 2026-12-13T04:00:00Z
  records read: 57599, observations loaded: 57599, indicators ok: 18, failed: 0
  run 2 finished with exit code 0 in 29.7s at 2026-12-13T04:00:30Z
  ```
- A run that fails (for example, the database is down) is logged as `failed: ...`, and the next scheduled run still happens.
- `ETL_INTERVAL_HOURS=0`, or unset when running locally, runs once and exits with the usual codes (`0`, `1`, `2`).
- To change the interval, set it in `.env`, then run `docker compose up -d`.

### Incremental loads

Re-downloading everything every run is slow and mostly pointless, because old years rarely change. So:

- An indicator that already loaded successfully in an earlier run only re-fetches the last `ETL_REFRESH_YEARS` years (default `3`, minimum `1`). The filter is `$filter=TimeDim ge <year>`. Filtering by date is not supported by the API.
- An indicator that has never loaded successfully (for example, one just added to the catalog) loads in full.
- Every run is recorded in the `load_runs` table (`started_at`, `finished_at`, `status`, and the indicators that loaded). An indicator counts as loaded once it appears there.
- `--full` reloads every year of every indicator, for example after a change to the data model:
  ```bash
  docker compose run --rm -e ETL_INTERVAL_HOURS=0 etl --full
  ```
  With `--full` set on a scheduled run, every scheduled run is full.

A normal incremental run prints `incremental: 18, full: 0` and reads about a tenth of the rows of a full run. Revisions older than the window are only picked up by `--full`.

## Raw data (bronze layer)

Every page the ETL receives from GHO is saved unchanged in `data/bronze/<INDICATOR>/`, with the run's UTC start time in the file name, for example `data/bronze/MALARIA_EST_CASES/20261214T090000Z_skip0000000.json`. The folder is git-ignored and mounted into the `etl` container, so it stays on your machine.

Silver (`observations`) can be rebuilt from these files without calling the API:

```bash
docker compose run --rm -e ETL_INTERVAL_HOURS=0 etl --from-bronze
```

The replay reads every saved run, oldest first, and always covers all years. Later runs overwrite earlier rows on load. A run that failed midway leaves its completed pages in `data/bronze`, and a replay loads those pages only. To get the data without running the ETL, you need a run that completed, or a copy of `data/bronze`.

Layers: bronze is `data/bronze`, silver is the `observations` table (clean, one row per indicator, country, year and breakdown), and gold is the `gold_observations` view (see below).

## Questions the dashboard answers

Pick an indicator in the dashboard and these questions follow:

1. **How does the value change over time?** How has each country's value changed since 2000? The *Value over time* panel shows one line per country.
2. **Where does each country stand now?** The latest value of each selected country. The *Latest value per country* panel shows it, with the year it was measured.
3. **Where does a number come from?** The *Observations* table shows the source value text, its range (low and high) and the year, for every row behind the charts.

Project question: *which countries carry the highest malaria and HIV burden, and how has it changed?* Malaria and HIV indicators are in the list. Hepatitis B and C only have breakdowns (`DATANATURE_*`), so pick a breakdown first.

## Data quality

Each record is checked before it is loaded. A record that cannot become a valid observation is **rejected**: it is not loaded, and the run counts it by reason instead of dropping it silently. A run that rejects records prints the counts, for example `rejected 3: year out of range`.

| Reason | Rule |
|---|---|
| `missing indicator or country` | `IndicatorCode` or `SpatialDim` is absent or blank |
| `missing year` / `invalid year` | `TimeDim` is absent or not a whole number |
| `year out of range` | `TimeDim` is outside 1900–2100 |
| `invalid number` | `NumericValue`, `Low` or `High` is not a number |
| `low above high` | `Low` is greater than `High` |

Values that are not usable but do not make the row wrong are cleaned, not rejected: text is trimmed, empty text becomes null, infinite or NaN numbers become null, and an unparseable `Date` becomes a null `source_updated`. The original `Value` text is always kept, because it can carry ranges such as `580 [<500 - 660]`.

## Gold layer

`gold_observations` is a view over `observations`, `countries` and `population`. It keeps only country-level rows (`spatial_type = 'COUNTRY'`), so WHO regions and income groups never appear next to countries, and adds the country name, WHO region and the country's population for that year (`population`, from the World Bank; `NULL` when the World Bank has no figure). It holds no data: `src/etl/gold.py` drops and recreates it after every load, so it cannot go stale. The dashboard reads only this view.

## Database schema

The tables are created and changed by numbered migrations in `src/etl/migrations.py`. Each migration runs once, in order, and is recorded in the `schema_migrations` table, so a database created by an older version is upgraded the next time the ETL starts. The migrations are idempotent (`IF NOT EXISTS`), so a database that predates the ledger is also safe to start on.

| Version | Change |
|---|---|
| 1 | Base tables: `observations`, `load_runs`, `countries`, `indicators` |
| 2 | Provenance columns on `observations`: `dimension_type`, `spatial_type`, `data_source`, `comments`, `source_updated` |
| 3 | `population` table: World Bank population by country and year |

To change the schema, add a new migration with the next number and never edit one that has shipped. A database whose version is newer than the ETL's is refused at start-up, so an old ETL never writes into a schema it does not know. Check the current version with `SELECT max(version) FROM schema_migrations;`.

**Duplicates.** A row in `observations` is identified by `(indicator_code, country_code, year, dimension)`. Within one indicator, a repeated record for the same key is not loaded: the last copy is kept (so a replay from bronze keeps the newest revision) and each earlier copy is counted as `rejected N: duplicate key`. Across runs, the upsert on the same key updates the row instead of inserting a second one.

## Checking that it works

**1. Did the run succeed?** The last lines of the ETL log show a summary:

```bash
docker compose logs etl
# records read: 27061, observations loaded: 27061, indicators ok: 8, failed: 0
```

The exit code is `0` when every indicator loads, and `1` if any indicator fails (the failed indicator is printed to stderr).

**2. Are the rows in the database?** Open a `psql` shell inside the database container:

```bash
docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"
```

Or run one query directly (`gho` is the default user and database name from `.env.example`):

```bash
docker compose exec -T postgres psql -U gho -d gho -c "SELECT indicator_code, COUNT(*) FROM observations GROUP BY 1 ORDER BY 1;"
```

Example: new HIV infections in Uruguay, by year:

```sql
SELECT year, numeric_value, value_text
FROM observations
WHERE indicator_code = 'HIV_0000000026' AND country_code = 'URY'
ORDER BY year;
```

**3. Connect with a GUI client** (DBeaver, TablePlus, etc.). PostgreSQL is published on `127.0.0.1` only:

| Setting  | Value       |
|----------|-------------|
| Host     | `localhost` |
| Port     | `5432`      |
| Database | value of `POSTGRES_DB` |
| User     | value of `POSTGRES_USER` |
| Password | value of `POSTGRES_PASSWORD` |

**4. Run the tests** against a separate test database, never the one with real data (the integration tests drop the `observations` table):

```bash
docker compose exec postgres createdb -U gho gho_test
TEST_DATABASE_URL=postgresql://gho:<POSTGRES_PASSWORD>@localhost:5432/gho_test uv run pytest
```

Without `TEST_DATABASE_URL`, the database tests are skipped and everything else runs.

## Configuration

Settings come from environment variables. Docker Compose reads them from `.env`.

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `POSTGRES_USER` | yes (Docker) | `gho` in `.env.example` | Database user |
| `POSTGRES_PASSWORD` | yes (Docker) | `change-me` in `.env.example` | Database password. Use letters and digits only: it is put inside a URL. |
| `POSTGRES_DB` | yes (Docker) | `gho` in `.env.example` | Database name |
| `DATABASE_URL` | yes (local runs) | none | Full connection string, e.g. `postgresql://gho:pw@localhost:5432/gho`. Compose builds it from the `POSTGRES_*` variables. |
| `GHO_BASE_URL` | no | `https://ghoapi.azureedge.net/api` | GHO API base URL |
| `ETL_PAGE_SIZE` | no | `500` | Rows requested per API page |
| `ETL_INTERVAL_HOURS` | no | `12` in Compose, unset locally | Hours between runs. Empty or `0` runs once and exits. |
| `ETL_REFRESH_YEARS` | no | `3` | Recent years re-fetched on incremental runs (at least `1`) |
| `ETL_CATALOG_PATH` | no | `config/diseases.toml` | Disease catalog file |
| `ETL_BRONZE_DIR` | no | `data/bronze` | Where raw GHO pages are saved |
| `GRAFANA_ADMIN_PASSWORD` | yes (Docker) | `change-me` in `.env.example` | Password for the Grafana `admin` user |
| `GRAFANA_DB_USER` | yes (Docker) | `grafana_ro` in `.env.example` | Read-only PostgreSQL role used by Grafana |
| `GRAFANA_DB_PASSWORD` | yes (Docker) | `change-me` in `.env.example` | Password of the read-only role. Letters and digits only. |
| `TEST_DATABASE_URL` | no | none | Enables the database tests. The database name must end in `_test`; the tests refuse any other name because they drop tables. |

Never commit `.env`. It is git-ignored; `.env.example` is the template.

## Query API

With `docker compose up`, a read-only API runs on `http://127.0.0.1:8000`. Interactive docs are at `/docs`.

| Endpoint | What it does |
|---|---|
| `GET /health` | Liveness: the process is up (no database call) |
| `GET /readyz` | Readiness: the database answers and the `observations` table exists. Returns `503` otherwise |
| `GET /indicators?q=&include_archived=false` | Search indicators by code or name |
| `GET /countries?q=&region=` | Search countries, optionally by WHO region code (e.g. `AMR`) |
| `GET /observations?indicator=&country=&dimension=&from_year=&to_year=&limit=&offset=` | Observations with country and region names. `country` can be repeated. `limit` is at most 5000 |
| `GET /indicators/{code}/latest?dimension=` | Latest year with a value, per country |

```bash
curl "http://127.0.0.1:8000/indicators?q=malaria"
curl "http://127.0.0.1:8000/observations?indicator=MALARIA_EST_CASES&country=BRA&country=IND&from_year=2020"
```

The API connects with a read-only session setting, so it cannot write. Use `/readyz` for readiness checks: it returns `503` until the ETL has created the tables. The names in `/observations` come from `countries`, which every ETL run refreshes.

Run it locally without Docker (needs `DATABASE_URL`):

```bash
uv run uvicorn src.api.app:create_app --factory --port 8000
```

## Dashboard (Grafana)

With `docker compose up`, Grafana runs on `http://127.0.0.1:3000`. Log in as `admin` with the password `GRAFANA_ADMIN_PASSWORD` from `.env`.

The dashboard **WHO GHO indicators** is provisioned, so there is nothing to set up. Open it directly at `http://127.0.0.1:3000/d/who-gho`, or go to Dashboards and pick "WHO GHO indicators".

- **Indicator**: the 18 catalog indicators that have data. The dashboard opens on `MALARIA_EST_CASES`.
- **Breakdown**: some indicators are split by a dimension, for example `DATANATURE_COUNTRYREPORTED` (reported by the country) or `DATANATURE_MODELLED` (WHO estimate). Pick one; `no breakdown` is used for most indicators.
- **Countries**: one or more, or all. The list has only countries with values for the indicator's data; WHO regions and income groups are not in it.
- **From year / To year**: free text, used by every panel.
- Panels: value over time per country, latest value per country, and the raw observations table.

If a panel is empty, the selected country has no values for that indicator and breakdown. Try another breakdown or country.

Grafana reads PostgreSQL through the `grafana_ro` role, which can only `SELECT`. The role is created by `postgres/init/10-grafana-readonly.sh`, which runs when the database volume is first created. For a volume that already exists, run it once:

```bash
docker compose exec postgres sh /docker-entrypoint-initdb.d/10-grafana-readonly.sh
```

The script is safe to run again. Set `GRAFANA_DB_USER` and `GRAFANA_DB_PASSWORD` in `.env`.

Not included yet: a world map panel.

## Reference tables

Lookup tables come from the GHO dimensions, and `population` from the World Bank. Every ETL run refreshes all three before it loads observations (not with `--from-bronze`, which makes no requests). A failed refresh is printed as `FAILED reference ...` and the run continues. To refresh one table on its own:

```bash
docker compose run --rm etl --refresh-reference countries   # 234 countries with WHO region
docker compose run --rm etl --refresh-reference indicators  # ~3,100 indicator codes and names
docker compose run --rm etl --refresh-reference population  # World Bank population, 1960-2025 (~17,000 rows)
```

- `countries(code, name, region_code, region_name)`. Joining it to `observations` on `country_code` gives names. About 11 observation codes are WHO regions and World Bank groups (for example `AFR`, `GLOBAL`, `WB_LMI`) rather than countries, so they have no row here.
- `indicators(code, name, language, archived)`. `archived` is true when GHO's name starts with "Archived" (34 of them). Catalog indicators are all current.

## Adding a disease

Add a table to [`config/diseases.toml`](config/diseases.toml) with the GHO indicator codes:

```toml
[diseases.measles]
indicators = ["MEASLES_0000000001"]  # example code, check the real one first
```

To find codes, list the indicators: `https://ghoapi.azureedge.net/api/Indicator`. Check a code before adding it: `https://ghoapi.azureedge.net/api/<CODE>?$top=1` must return rows. No code change is needed.

## Local development (without Docker)

Requirements: Python 3.13, [uv](https://docs.astral.sh/uv/getting-started/installation/), and a PostgreSQL you can reach (the Compose `postgres` service works: `docker compose up -d postgres`).

```bash
uv sync                                          # install dependencies
export DATABASE_URL=postgresql://gho:<POSTGRES_PASSWORD>@localhost:5432/gho
uv run python -m src.etl hiv                     # or no argument for all diseases
uv run ruff check && uv run ruff format --check  # lint
uv run ty check                                  # type check
uv run pytest                                    # tests
```

## Architecture

The pipeline follows Extract → Transform → Load. Each stage is behind a small interface, so a source, a transform or a target can be replaced without touching the others.

| Module | Role |
|---|---|
| `src/etl/http.py` | JSON over HTTP with retries and backoff (standard library only) |
| `src/etl/extract.py` | `GhoExtractor`: pages through `$top`/`$skip` for each indicator |
| `src/etl/transform.py` | `GhoTransformer`: GHO row → `Observation`. Keeps `NumericValue` and the original `Value` text. Rejects unusable rows (see below) |
| `src/etl/load.py` | `PostgresLoader`: upsert on (indicator, country, year, dimension), and the `load_runs` log. `PostgresReferenceLoader`: `countries` and `indicators` tables |
| `src/etl/pipeline.py` | `Pipeline`: runs the three stages per indicator; a failed indicator does not stop the run. Computes the incremental year window |
| `src/etl/reference.py` | `GhoReferenceSource`: reads the countries and indicators dimensions from GHO and upserts them |
| `src/etl/worldbank.py` | `WorldBankSource`: second source. Reads total population per country and year, saves the raw response to bronze (`WB_SP.POP.TOTL`) and upserts `population` |
| `src/etl/migrations.py` | Numbered schema migrations, recorded in `schema_migrations`; refuses a newer schema |
| `src/etl/gold.py` | `refresh_gold`: recreates the `gold_observations` view after each load |
| `src/etl/bronze.py` | `BronzeStore` writes each raw page; `BronzeExtractor` replays them (`--from-bronze`) |
| `src/etl/schedule.py` | `run_every`: repeats a run on the `ETL_INTERVAL_HOURS` interval |
| `src/etl/domain.py` | Dataclasses: `Observation`, `Country`, `Indicator`, `Population` |
| `src/etl/catalog.py` | Reads `config/diseases.toml` |
| `src/etl/config.py` | Settings from environment variables |
| `src/etl/__main__.py` | Command-line entry point |
| `src/api/app.py` | Read-only FastAPI app (`create_app`), served by uvicorn |

Data model:

- `observations`, primary key `(indicator_code, country_code, year, dimension)`. `numeric_value` may be `NULL` when GHO has no number; `value_text` keeps GHO's text (it can include ranges such as `580 [<500 - 660]`).
  - `dimension` joins GHO's `Dim1`, `Dim2` and `Dim3` with `/`, so two breakdowns never overwrite each other. `dimension_type` names them in the same order (for example `SEX/AGEGROUP`).
  - Provenance: `spatial_type` (`COUNTRY`, `REGION`, `GLOBAL`, ...) tells country rows from region and group rows; `data_source`, `comments` and `source_updated` (GHO's `Date`) say where a value comes from and when it was last changed.
  - Columns added after the first release are empty until a full load: run `docker compose run --rm -e ETL_INTERVAL_HOURS=0 etl --full` once.
- `countries(code, name, region_code, region_name)` and `indicators(code, name, language, archived)`, from the reference refresh.
- `population(country_code, year, population)`, from the World Bank refresh. Keyed like `countries` by ISO3 code, so it joins to `observations` on `country_code` and `year`.
- `load_runs(id, started_at, finished_at, status, indicators)`: one row per ETL run. Incremental loads read it to know which indicators already loaded.

## Contributing and branch protection

Two long-lived branches, both protected by repository rulesets:

- **`dev`**: integration branch. All feature work is merged here first.
- **`main`**: stable branch. Only receives finished work, promoted from `dev`.

Rules on both branches:

- Direct pushes are not allowed. All changes go through a pull request.
- Force pushes and deletion are blocked.
- Only **rebase** merges are allowed (no squash, no merge commits).
- Required status check: `checks` (lint, format, type check and tests) from the CI workflow, on a GitHub-hosted runner. Tests that need PostgreSQL are skipped in CI unless a database is configured.

Workflow:

1. Create a feature branch from `dev`.
2. Commit your changes and open a pull request **into `dev`**.
3. Wait for the checks to finish green, then rebase-merge into `dev`.
4. When `dev` is ready for release, open a pull request from `dev` into `main` and rebase-merge it.

## Data integrity and strict failure handling

### Raw data preservation
Successful WHO GHO and World Bank responses
are stored using their original HTTP body bytes,
without JSON re-serialization.

### Data versioning and integrity
Each new bronze snapshot has a metadata manifest
stored under `data/bronze/_manifests/`.

The manifest contains:
- Indicator identifier
- Run identifier
- Page offset
- File name
- File size in bytes
- SHA-256 checksum
- Original bytes preservation status

During GHO bronze replay, checksums are verified
when a manifest is available. Corrupted files
are rejected. Legacy files without manifests
remain readable but are not integrity-verified.

### Fail-fast execution
By default, an extraction failure stops the
processing of subsequent indicators.

A reference source failure stops the ETL run
with exit code 1.

The gold refresh is skipped when an indicator
fails. Previously loaded data is not rolled back.

### Local validation
- 80 tests passed
- 24 PostgreSQL-dependent tests skipped
- 0 failed tests
- Ruff and type checking passed

Full database integration testing remains required.

## Data integrity and reliability improvements

- Original HTTP response bytes are preserved for
  successful WHO and World Bank data extractions.
- Bronze snapshots include metadata manifests
  with SHA-256 checksums, timestamps and file sizes.
- GHO bronze replay verifies file integrity when
  a manifest is available.
- Corrupted files are rejected.
- Source URLs, timestamps and response sizes
  are logged during extraction.
- Fail-fast execution stops subsequent processing
  when an indicator or reference extraction fails.
- Gold refresh is skipped after an indicator failure.

Limitations:
- Legacy files without manifests are not verified.
- Previously loaded data is not rolled back on failure.
- Long-term snapshot storage remains an improvement.

## License

See [LICENSE](LICENSE).
