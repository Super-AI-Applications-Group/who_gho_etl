# Script: slides 11 to 16 (WHO_GHO_ETL_Presentation_Updated.pptx)

Time for this part: 3:05 according to the speaker notes in the deck.

Each section has the script to read aloud, then the deck corrections needed. The script states only what the code does on `dev`. The deck text has claims that the code does not support; the corrections are listed under each slide.

## Slide 11 · Orchestration (0:50)

"The whole pipeline starts with one command: `docker compose up --build`. It starts PostgreSQL, the ETL, the FastAPI API and Grafana. The ETL runs at startup and then every 12 hours, configurable with `ETL_INTERVAL_HOURS`.

Loads are incremental. By default we reload the last 3 years (`ETL_REFRESH_YEARS`). With `--full` we reload all years.

If extraction fails for one indicator, the error is logged, the other indicators keep running, and the gold layer is refreshed anyway. The process exits with code 1. If loading a reference table (countries or population) fails, the process stops: that is fail-fast. Data already loaded is not rolled back."

**Deck status: updated.** The failure line now reads: "Indicator failure: logged, other indicators continue, gold refreshed, exit code 1. Reference table failure: stops (fail-fast)."


## Slide 12 · Reproducibility (0:50)

"The version is pinned with tags v1.0 and v1.1. `uv.lock` pins the dependencies, and the Docker images are tagged. The schema changes only through numbered migrations. Each run saves its raw responses to bronze with a timestamp, and they can be reprocessed from there with `--from-bronze`.

On the `dev` branch the test suite gives 76 passed and 24 skipped. The 24 skipped tests need PostgreSQL, and we did not run them here because Docker was not running. Ruff and the type checker pass. We have not yet verified that the v1.1 tag reproduces from scratch."

**Deck status: updated.** Shows 76 passed and 24 skipped. "Latest local run on dev." SHA-256 and replay wording removed. Notes no longer mention five new tests.


## Slide 13 · Limitations (0:40)

"What is still not right:

- Coverage: 216 of 234 WHO codes have a World Bank population match. The other 18 have no population value.
- Older revisions of the data need a full reload.
- Integrity: valid responses are stored as received in bronze. Older snapshots have no integrity check.
- Failures: there is no rollback. A failure can leave partial data behind.
- Traceability: it is not confirmed that the log records the source URL of each extraction.
- Pending: full database integration tests, durable snapshot storage, and a world map."

**Deck status: updated.** Fail-fast is limited to reference tables. Manifest wording removed.


## Slide 14 · Team (0:15)

"Work split: Guillem Gonzalo handled infrastructure (Docker Compose, PostgreSQL, Grafana, API) and extraction (GHO, World Bank, retries, bronze). David Larrosa handled transformation (silver, normalization, rejections and data quality). Oumayma Chikhaoui handled loading (idempotent load, migrations and gold)."

**Deck status: updated.** Notes now say "Agreed work split" instead of "all three members contributed". Confirm David's and Oumayma's parts with the group before the presentation.


## Slide 15 · Conclusion (0:30)

"Three points. Reliable: retries, logs, quality checks and idempotent loading. Reproducible: bronze, silver and gold layers, with versioned code and schema. Useful: an interactive Grafana dashboard and a read-only FastAPI API, so users can check the health values.

The repository is on GitHub. Now the demo and questions."

## Slide 16 · References (0:00)

"Not presented. Kept for questions. The sources are the WHO GHO OData API and the World Bank indicator SP.POP.TOTL."

## Summary of deck changes

Applied to `WHO_GHO_ETL_Presentation_Updated.pptx` to match `dev`:

1. Slide 5: removed SHA-256 manifests and GHO checksum replay; replay described as from bronze.
2. Slide 11: fail-fast limited to reference tables; indicator failures continue, gold refreshed, exit code 1.
3. Slide 12: 80 → 76 passed; branch line now "dev"; SHA-256 and replay removed; "five new tests" removed from notes.
4. Slide 13: removed manifest wording; fail-fast limited to reference tables.
5. Slide 14: removed "all three members contributed".

Not changed: slide 3 population range "1960–2025" (not in code, unverified) and slide 6 GDPR statement (legal, not code).
