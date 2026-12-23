"""TaskRunner with a real thread pool: work runs off the UI thread, results come back on it."""

import threading

import pytest

from window.task_runner import MAX_THREADS, TaskRunner

TIMEOUT_MS = 5000


@pytest.fixture
def runner(qtbot):
    r = TaskRunner()
    yield r
    r.shutdown()


def test_work_runs_off_the_main_thread_and_result_returns_on_it(runner, qtbot):
    main = threading.get_ident()
    seen = {}

    def work():
        seen["worker"] = threading.get_ident()
        return 42

    runner.run(work, on_success=lambda value: seen.update(value=value, callback=threading.get_ident()))
    qtbot.waitUntil(lambda: "value" in seen, timeout=TIMEOUT_MS)

    assert seen["value"] == 42
    assert seen["worker"] != main
    assert seen["callback"] == main


def test_errors_go_to_on_error(runner, qtbot):
    errors = []

    def work():
        raise ValueError("boom")

    runner.run(work, on_success=lambda _: pytest.fail("no success expected"), on_error=errors.append)
    qtbot.waitUntil(lambda: bool(errors), timeout=TIMEOUT_MS)

    assert isinstance(errors[0], ValueError)


def test_only_latest_result_per_channel_is_delivered(runner, qtbot):
    release_first = threading.Event()
    delivered = []

    def slow():
        release_first.wait(TIMEOUT_MS / 1000)
        return "first"

    runner.run(slow, on_success=delivered.append, channel="content")
    runner.run(lambda: "second", on_success=delivered.append, channel="content")
    qtbot.waitUntil(lambda: delivered == ["second"], timeout=TIMEOUT_MS)
    release_first.set()
    qtbot.waitUntil(runner.is_idle, timeout=TIMEOUT_MS)

    assert delivered == ["second"]


def test_stale_errors_are_dropped_too(runner, qtbot):
    release = threading.Event()
    errors = []

    def slow_failure():
        release.wait(TIMEOUT_MS / 1000)
        raise ValueError("stale")

    runner.run(slow_failure, on_success=lambda _: None, on_error=errors.append, channel="keys")
    runner.cancel("keys")
    release.set()
    qtbot.waitUntil(runner.is_idle, timeout=TIMEOUT_MS)

    assert errors == []


def test_channels_are_independent(runner, qtbot):
    delivered = []
    runner.run(lambda: "a", on_success=delivered.append, channel="keys")
    runner.run(lambda: "b", on_success=delivered.append, channel="content")
    qtbot.waitUntil(lambda: len(delivered) == 2, timeout=TIMEOUT_MS)
    assert sorted(delivered) == ["a", "b"]


def test_cancel_all_drops_everything_in_flight(runner, qtbot):
    release = threading.Event()
    delivered = []

    def slow():
        release.wait(TIMEOUT_MS / 1000)
        return "late"

    runner.run(slow, on_success=delivered.append, channel="a")
    runner.run(slow, on_success=delivered.append)  # no channel
    runner.cancel_all()
    release.set()
    qtbot.waitUntil(runner.is_idle, timeout=TIMEOUT_MS)

    assert delivered == []


def test_inline_mode_runs_synchronously():
    runner = TaskRunner(inline=True)
    delivered, errors = [], []

    runner.run(lambda: 1, on_success=delivered.append)
    runner.run(lambda: 1 / 0, on_success=delivered.append, on_error=errors.append)

    assert delivered == [1]
    assert isinstance(errors[0], ZeroDivisionError)
    assert runner.is_idle()


def test_unhandled_error_without_on_error_is_logged(runner, qtbot, caplog):
    def work():
        raise RuntimeError("nobody listens")

    runner.run(work, on_success=lambda _: None)
    qtbot.waitUntil(runner.is_idle, timeout=TIMEOUT_MS)
    qtbot.waitUntil(lambda: "nobody listens" in caplog.text, timeout=TIMEOUT_MS)


def test_stale_results_are_handed_to_on_discard(runner, qtbot):
    """Dropped results may own resources (e.g. an open connection) that must still be released."""
    release = threading.Event()
    delivered, discarded = [], []

    def slow():
        release.wait(TIMEOUT_MS / 1000)
        return "resource"

    runner.run(slow, on_success=delivered.append, on_discard=discarded.append, channel="connect")
    runner.cancel("connect")
    release.set()
    qtbot.waitUntil(runner.is_idle, timeout=TIMEOUT_MS)

    assert (delivered, discarded) == ([], ["resource"])


def test_shutdown_without_waiting_returns_immediately(qtbot):
    runner = TaskRunner()
    release = threading.Event()
    runner.run(lambda: release.wait(TIMEOUT_MS / 1000), on_success=lambda _: None)

    runner.shutdown(wait_ms=0)

    assert not runner.is_idle()  # still running; result will be dropped
    release.set()
    qtbot.waitUntil(runner.is_idle, timeout=TIMEOUT_MS)


# --- shutdown: the event loop may already be gone (Cmd+Q), results must still be released ----


def test_result_finishing_after_shutdown_is_discarded_on_the_worker(qtbot):
    runner = TaskRunner()
    release = threading.Event()
    discarded = threading.Event()
    seen = {}

    def work():
        release.wait(TIMEOUT_MS / 1000)
        return "conn"

    def on_discard(result):
        seen.update(result=result, thread=threading.get_ident())
        discarded.set()

    runner.run(work, on_success=lambda _: seen.update(delivered=True), on_discard=on_discard)
    runner.shutdown(wait_ms=0)
    release.set()

    assert discarded.wait(TIMEOUT_MS / 1000)  # no event processing needed
    assert seen["result"] == "conn" and seen["thread"] != threading.get_ident()
    assert "delivered" not in seen
    assert runner.is_idle()


def test_result_waiting_for_delivery_is_discarded_by_shutdown(qtbot):
    runner = TaskRunner()
    finished = threading.Event()
    discarded = []

    def work():
        finished.set()
        return "conn"

    runner.run(work, on_success=lambda _: discarded.append("delivered"), on_discard=discarded.append)
    assert finished.wait(TIMEOUT_MS / 1000)
    runner._pool.waitForDone(TIMEOUT_MS)  # finished, but its delivery is still queued (no events processed)

    runner.shutdown(wait_ms=0)

    assert discarded == ["conn"]
    qtbot.wait(50)  # the queued delivery must not hand it out a second time
    assert discarded == ["conn"]
    assert runner.is_idle()


def test_errors_after_shutdown_are_not_discarded(qtbot):
    runner = TaskRunner()
    release = threading.Event()
    discarded = []

    def work():
        release.wait(TIMEOUT_MS / 1000)
        raise ValueError("boom")

    runner.run(work, on_success=lambda _: None, on_discard=discarded.append)
    runner.shutdown(wait_ms=0)
    release.set()
    runner._pool.waitForDone(TIMEOUT_MS)

    assert discarded == []
    assert runner.is_idle()


def test_run_after_shutdown_is_ignored(qtbot, caplog):
    runner = TaskRunner()
    runner.shutdown(wait_ms=0)
    called = []

    runner.run(lambda: called.append("work"), on_success=called.append)
    runner._pool.waitForDone(TIMEOUT_MS)
    qtbot.wait(20)

    assert called == []
    assert runner.is_idle()
    assert "after shutdown" in caplog.text


def test_tasks_never_started_do_not_keep_runner_busy_after_shutdown(qtbot):
    runner = TaskRunner()
    release = threading.Event()
    for _ in range(MAX_THREADS + 3):  # more than the pool runs at once
        runner.run(lambda: release.wait(TIMEOUT_MS / 1000), on_success=lambda _: None)

    runner.shutdown(wait_ms=0)
    release.set()
    runner._pool.waitForDone(TIMEOUT_MS)

    assert runner.is_idle()
