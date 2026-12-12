"""Repeat a run on a fixed interval, keeping the loop alive when one run fails."""

import time
from collections.abc import Callable
from datetime import UTC, datetime

SECONDS_PER_HOUR = 3600


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_every(
    run_once: Callable[[], int],
    interval_hours: float,
    *,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
    max_runs: int | None = None,
) -> None:
    """Call ``run_once`` now, then again every ``interval_hours``.

    An exception from a run is logged and does not stop the loop. ``max_runs``
    exists so tests can stop the loop; production passes None and loops forever.
    """
    runs = 0
    while max_runs is None or runs < max_runs:
        runs += 1
        started = time.monotonic()
        log(f"run {runs} started at {_now()}")
        try:
            code = run_once()
            outcome = f"finished with exit code {code}"
        except Exception as exc:  # noqa: BLE001 - keep the schedule alive; next run retries
            outcome = f"failed: {type(exc).__name__}: {exc}"
        elapsed = time.monotonic() - started
        log(f"run {runs} {outcome} in {elapsed:.1f}s at {_now()}")
        if max_runs is not None and runs >= max_runs:
            break
        sleep(interval_hours * SECONDS_PER_HOUR)
