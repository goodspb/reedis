"""Run blocking work (Redis calls) on a thread pool and deliver results back on the UI thread.

Qt widgets may only be touched from the main thread, so callbacks are always invoked there.
Results can be grouped by *channel*: starting a new task on a channel makes earlier tasks on
it stale, and stale results are dropped (e.g. clicking key A then key B shows only B).
"""

import itertools
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot

logger = logging.getLogger(__name__)

MAX_THREADS = 4
SHUTDOWN_WAIT_MS = 2000

OnSuccess = Callable[[Any], None]
OnError = Callable[[BaseException], None]


@dataclass(frozen=True)
class _Pending:
    on_success: OnSuccess
    on_error: OnError | None
    on_discard: OnSuccess | None
    channel: str | None
    generation: int  # channel generation at submit time
    epoch: int  # cancel_all() epoch at submit time


class _Signals(QObject):
    # (task id, result, error); emitted from the worker thread.
    finished = Signal(int, object, object)


class _Task(QRunnable):
    def __init__(self, task_id: int, work: Callable[[], Any], signals: _Signals):
        super().__init__()
        self._task_id = task_id
        self._work = work
        self._signals = signals

    def run(self) -> None:
        try:
            result, error = self._work(), None
        except BaseException as exc:  # delivered to on_error on the UI thread
            result, error = None, exc
        self._signals.finished.emit(self._task_id, result, error)


class TaskRunner(QObject):
    def __init__(self, parent: QObject | None = None, *, inline: bool = False):
        """``inline=True`` runs work synchronously in ``run()`` (for tests); no threads involved."""
        super().__init__(parent)
        self._inline = inline
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(MAX_THREADS)
        self._ids = itertools.count()
        self._pending: dict[int, _Pending] = {}
        # Kept alive until delivery: a _Signals deleted mid-flight would lose the result.
        self._signals: dict[int, _Signals] = {}
        self._generations: dict[str, int] = {}
        self._epoch = 0

    def run(
        self,
        work: Callable[[], Any],
        *,
        on_success: OnSuccess,
        on_error: OnError | None = None,
        on_discard: OnSuccess | None = None,
        channel: str | None = None,
    ) -> None:
        """Run ``work()`` off the UI thread, then call ``on_success(result)`` or ``on_error(exc)`` on it.

        If the result turns stale it is passed to ``on_discard`` instead (on the UI thread), so
        results owning resources (open connections) can release them.
        """
        generation = self._bump(channel)
        if self._inline:
            self._call(on_success, on_error, *self._run_inline(work))
            return
        task_id = next(self._ids)
        self._pending[task_id] = _Pending(on_success, on_error, on_discard, channel, generation, self._epoch)
        signals = _Signals()
        # QueuedConnection to a slot of this main-thread object: delivery happens on the UI thread.
        signals.finished.connect(self._deliver, Qt.ConnectionType.QueuedConnection)
        self._signals[task_id] = signals
        self._pool.start(_Task(task_id, work, signals))

    def cancel(self, channel: str) -> None:
        """Drop the result of any task still running on ``channel``."""
        self._bump(channel)

    def cancel_all(self) -> None:
        """Drop the results of every task still running."""
        self._epoch += 1

    def is_idle(self) -> bool:
        """True when no task is running or waiting for its result to be delivered."""
        return not self._pending

    def shutdown(self, wait_ms: int = SHUTDOWN_WAIT_MS) -> None:
        """Drop all results, discard queued tasks and wait up to ``wait_ms`` for running ones."""
        self.cancel_all()
        self._pool.clear()
        self._pool.waitForDone(wait_ms)

    def _bump(self, channel: str | None) -> int:
        if channel is None:
            return 0
        self._generations[channel] = self._generations.get(channel, 0) + 1
        return self._generations[channel]

    @staticmethod
    def _run_inline(work: Callable[[], Any]) -> tuple[Any, BaseException | None]:
        try:
            return work(), None
        except BaseException as exc:
            return None, exc

    @Slot(int, object, object)
    def _deliver(self, task_id: int, result: Any, error: BaseException | None) -> None:
        pending = self._pending.pop(task_id, None)
        self._signals.pop(task_id, None)
        if pending is None:
            return
        if self._is_stale(pending):
            if error is None and pending.on_discard is not None:
                pending.on_discard(result)
            return
        self._call(pending.on_success, pending.on_error, result, error)

    def _is_stale(self, pending: _Pending) -> bool:
        if pending.epoch != self._epoch:
            return True
        return pending.channel is not None and self._generations.get(pending.channel) != pending.generation

    @staticmethod
    def _call(on_success: OnSuccess, on_error: OnError | None, result: Any, error: BaseException | None) -> None:
        if error is None:
            on_success(result)
        elif on_error is not None:
            on_error(error)
        else:
            logger.error("background task failed", exc_info=error)
