"""Run blocking work (Redis calls) on a thread pool and deliver results back on the UI thread.

Qt widgets may only be touched from the main thread, so callbacks are always invoked there.
Results can be grouped by *channel*: starting a new task on a channel makes earlier tasks on
it stale, and stale results are dropped (e.g. clicking key A then key B shows only B).

After shutdown() nothing is delivered any more, yet results owning resources still reach
``on_discard``: the event loop may already be gone (Cmd+Q), so shutdown() releases the results
already finished, and tasks finishing later release theirs on their worker thread.
"""

import itertools
import logging
import threading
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
    # Id of a task whose outcome waits in the outbox; emitted from the worker thread.
    finished = Signal(int)


class _Task(QRunnable):
    def __init__(self, task_id: int, work: Callable[[], Any], runner: TaskRunner):
        super().__init__()
        self._task_id = task_id
        self._work = work
        self._runner = runner

    def run(self) -> None:
        self._runner._started(self._task_id)
        try:
            result, error = self._work(), None
        except BaseException as exc:  # delivered to on_error on the UI thread
            result, error = None, exc
        self._runner._finish(self._task_id, result, error)


class TaskRunner(QObject):
    def __init__(self, parent: QObject | None = None, *, inline: bool = False):
        """``inline=True`` runs work synchronously in ``run()`` (for tests); no threads involved."""
        super().__init__(parent)
        self._inline = inline
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(MAX_THREADS)
        self._ids = itertools.count()
        self._generations: dict[str, int] = {}
        self._epoch = 0
        # Worker threads touch these when tasks finish; always hold the lock.
        self._lock = threading.Lock()
        self._pending: dict[int, _Pending] = {}
        self._outbox: dict[int, tuple[Any, BaseException | None]] = {}  # finished, not yet delivered
        # Kept alive until delivery: a _Signals deleted mid-flight would lose the notification.
        self._signals: dict[int, _Signals] = {}
        self._queued: dict[int, _Task] = {}  # submitted, not yet picked up by a pool thread
        self._closed = False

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

        If the result turns stale it is passed to ``on_discard`` instead, so results owning resources
        (open connections) can release them. ``on_discard`` runs on the UI thread, except after
        shutdown(), when it may run on a worker thread: it must be thread-safe.
        """
        if self._closed:
            logger.warning("task submitted after shutdown; ignored")
            return
        generation = self._bump(channel)
        if self._inline:
            self._call(on_success, on_error, *self._run_inline(work))
            return
        task_id = next(self._ids)
        signals = _Signals()
        # QueuedConnection to a slot of this main-thread object: delivery happens on the UI thread.
        signals.finished.connect(self._deliver, Qt.ConnectionType.QueuedConnection)
        with self._lock:
            self._pending[task_id] = _Pending(on_success, on_error, on_discard, channel, generation, self._epoch)
            self._signals[task_id] = signals
            task = self._queued[task_id] = _Task(task_id, work, self)
        self._pool.start(task)

    def cancel(self, channel: str) -> None:
        """Drop the result of any task still running on ``channel``."""
        self._bump(channel)

    def cancel_all(self) -> None:
        """Drop the results of every task still running."""
        self._epoch += 1

    def is_idle(self) -> bool:
        """True when no task is running or waiting for its result to be delivered."""
        with self._lock:
            return not self._pending

    def shutdown(self, wait_ms: int = SHUTDOWN_WAIT_MS) -> None:
        """Stop for good: drop queued tasks, wait up to ``wait_ms`` for running ones, deliver nothing more.

        Results already finished are discarded here; tasks still running discard theirs when they end.
        """
        self.cancel_all()
        with self._lock:
            # Tasks still queued never start, so they never own anything. tryTake is atomic: False means
            # a pool thread already took the task, which then finishes normally.
            for task_id, task in list(self._queued.items()):
                if self._pool.tryTake(task):
                    del self._queued[task_id]
                    self._pending.pop(task_id)
                    self._signals.pop(task_id)
        self._pool.waitForDone(wait_ms)
        with self._lock:
            self._closed = True
            finished = [(self._pending.pop(task_id), outcome) for task_id, outcome in self._outbox.items()]
            self._outbox.clear()
            self._signals.clear()
        for pending, (result, error) in finished:
            self._discard(pending, result, error)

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

    def _started(self, task_id: int) -> None:
        with self._lock:
            self._queued.pop(task_id, None)

    def _finish(self, task_id: int, result: Any, error: BaseException | None) -> None:
        """Worker thread: queue the outcome for the UI thread, or discard it right here once shut down."""
        with self._lock:
            if not self._closed:
                self._outbox[task_id] = (result, error)
                signals = self._signals[task_id]
            else:
                pending = self._pending.pop(task_id, None)
                signals = None
        if signals is not None:
            signals.finished.emit(task_id)
        elif pending is not None:
            self._discard(pending, result, error)

    @Slot(int)
    def _deliver(self, task_id: int) -> None:
        with self._lock:
            if task_id not in self._outbox:  # shutdown() already took care of it
                return
            result, error = self._outbox.pop(task_id)
            pending = self._pending.pop(task_id)
            self._signals.pop(task_id, None)
        if self._is_stale(pending):
            self._discard(pending, result, error)
            return
        self._call(pending.on_success, pending.on_error, result, error)

    def _is_stale(self, pending: _Pending) -> bool:
        if pending.epoch != self._epoch:
            return True
        return pending.channel is not None and self._generations.get(pending.channel) != pending.generation

    @staticmethod
    def _discard(pending: _Pending, result: Any, error: BaseException | None) -> None:
        if error is None and pending.on_discard is not None:
            pending.on_discard(result)

    @staticmethod
    def _call(on_success: OnSuccess, on_error: OnError | None, result: Any, error: BaseException | None) -> None:
        if error is None:
            on_success(result)
        elif on_error is not None:
            on_error(error)
        else:
            logger.error("background task failed", exc_info=error)
