# Script: slides 11 to 16 (WHO_GHO_ETL_Presentation_Updated.pptx)

Time for this part: 3:05 according to the speaker notes in the deck.

Each section has the script to read aloud, then the deck corrections needed. The script states only what the code does on `dev`. The deck text has claims that the code does not support; the corrections are listed under each slide.

## Slide 11 · Orchestration (0:50)

"The whole pipeline starts with one command: `docker compose up --build`. It starts PostgreSQL, the ETL, the FastAPI API and Grafana. The ETL runs at startup and then every 12 hours, configurable with `ETL_INTERVAL_HOURS`.

Loads are incremental. By default we reload the last 3 years (`ETL_REFRESH_YEARS`). With `--full` we reload all years.

If extraction fails for one indicator, the error is logged, the other indicators keep running, and the gold layer is refreshed anyway. The process exits with code 1. If loading a reference table (countries or population) fails, the process stops: that is fail-fast. Data already loaded is not rolled back."

**Deck corrections**
- The "Failure handling" line says "Fail-fast on indicator failure" and "Gold refresh skipped on indicator failure". Both are wrong on `dev`. Replace with: "Indicator failure: logged, other indicators continue, gold refreshed, exit code 1. Reference table failure: stops (fail-fast)."

## Slide 12 · Reproducibility (0:50)

"The version is pinned with tags v1.0 and v1.1. `uv.lock` pins the dependencies, and the Docker images are tagged. The schema changes only through numbered migrations. Each run saves its raw responses to bronze with a timestamp, and they can be reprocessed from there with `--from-bronze`.

On the `dev` branch the test suite gives 76 passed and 24 skipped. The 24 skipped tests need PostgreSQL, and we did not run them here because Docker was not running. Ruff and the type checker pass. We have not yet verified that the v1.1 tag reproduces from scratch."

**Deck corrections**
- "80 local tests passed" → 76 (on `dev`). The number 80 does not come from any branch. On Oumayma's branch it is 75 passed.
- "Latest verified local run on Oumayma's branch" → "Latest local run on dev".
- Remove "SHA-256 manifests" and "GHO replay verification". Neither exists in any branch.
- Speaker notes say "Five new tests were added". Cannot be verified. Remove.

## Slide 13 · Limitations (0:40)

"What is still not right:

- Coverage: 216 of 234 WHO codes have a World Bank population match. The other 18 have no population value.
- Older revisions of the data need a full reload.
- Integrity: valid responses are stored as received in bronze. Older snapshots have no integrity check.
- Failures: there is no rollback. A failure can leave partial data behind.
- Traceability: it is not confirmed that the log records the source URL of each extraction.
- Pending: full database integration tests, durable snapshot storage, and a world map."

**Deck corrections**
- Remove "legacy files without manifests remain unverified" and any mention of manifests.
- "Fail-fast stops later processing" → add "only for reference tables".

## Slide 14 · Team (0:15)

"Work split: Guillem Gonzalo handled infrastructure (Docker Compose, PostgreSQL, Grafana, API) and extraction (GHO, World Bank, retries, bronze). David Larrosa handled transformation (silver, normalization, rejections and data quality). Oumayma Chikhaoui handled loading (idempotent load, migrations and gold)."

**Deck corrections**
- The notes say "all three members contributed to the project". Cannot be verified: the `dev` history has a single author. Replace with "Agreed work split, each member with their own part." Confirm David's and Oumayma's parts with the group before the presentation.

## Slide 15 · Conclusion (0:30)

"Three points. Reliable: retries, logs, quality checks and idempotent loading. Reproducible: bronze, silver and gold layers, with versioned code and schema. Useful: an interactive Grafana dashboard and a read-only FastAPI API, so users can check the health values.

The repository is on GitHub. Now the demo and questions."

## Slide 16 · References (0:00)

"Not presented. Kept for questions. The sources are the WHO GHO OData API and the World Bank indicator SP.POP.TOTL."

## Summary of deck changes

1. Slide 11: fail-fast and gold refresh wording.
2. Slide 12: 80 → 76, remove SHA-256 and replay, fix the branch line.
3. Slide 13: remove manifest references, qualify fail-fast.
4. Slide 14: remove "all three members contributed".
5. Slide 12 notes: remove "Five new tests".

Not yet done: the deck itself has not been changed, and `GUION.md` still describes the 22-slide `main.pptx`.
