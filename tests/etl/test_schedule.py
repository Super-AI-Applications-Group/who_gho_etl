from src.etl.schedule import SECONDS_PER_HOUR, run_every


def test_runs_repeat_with_the_interval_between_them():
    sleeps: list[float] = []
    codes = iter([0, 1, 0])
    run_every(
        lambda: next(codes), 2, sleep=sleeps.append, log=lambda _: None, max_runs=3
    )
    # sleeps happen after each run except the last one
    assert sleeps == [2 * SECONDS_PER_HOUR, 2 * SECONDS_PER_HOUR]


def test_a_failed_run_does_not_stop_the_schedule():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("database is down")
        return 0

    logs: list[str] = []
    run_every(flaky, 1, sleep=lambda _: None, log=logs.append, max_runs=2)
    assert len(calls) == 2
    assert any("failed: ConnectionError: database is down" in line for line in logs)
    assert any("run 2 finished with exit code 0" in line for line in logs)


def test_each_run_is_logged_with_start_and_end():
    logs: list[str] = []
    run_every(lambda: 0, 1, sleep=lambda _: None, log=logs.append, max_runs=1)
    assert logs[0].startswith("run 1 started at ")
    assert logs[1].startswith("run 1 finished with exit code 0 in ")
