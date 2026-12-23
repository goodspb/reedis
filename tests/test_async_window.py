"""MainWindow with a real thread pool: slow Redis calls must not block the UI or show stale data."""

import threading

import pytest
from PySide6.QtWidgets import QMessageBox

from common.constant import CONNECT_BTN, DISCONNECT_BTN
from core import content_loader, redis_handler
from core import database_handler as dbh
from core.redis_handler import RedisSession
from tests.conftest import FakeRedis, key_list, make_connection, open_key
from window import content_panel
from window import main_window as mw
from window.task_runner import TaskRunner

TIMEOUT_MS = 5000


@pytest.fixture
def gate():
    event = threading.Event()
    yield event
    event.set()  # never leave a worker blocked


@pytest.fixture
def opened(fake_redis):
    return []


@pytest.fixture
def async_window(qtbot, db, fake_redis, fake_server, monkeypatch, gate, opened):
    dbh.add_or_edit_connections(make_connection(name="slow"), create=True)

    def slow_open(connection):
        gate.wait(TIMEOUT_MS / 1000)
        session = RedisSession(client=fake_redis, client_factory=lambda n: FakeRedis(server=fake_server, db=n))
        opened.append(session)
        return session

    monkeypatch.setattr(redis_handler, "open_redis_session", slow_open)
    w = mw.MainWindow(tasks=TaskRunner())
    qtbot.addWidget(w)
    yield w
    w.close()


def _connect(w, qtbot, gate):
    gate.set()
    w.ui.connectButton.click()
    qtbot.waitUntil(
        lambda: w.ui.connectButton.text() == DISCONNECT_BTN and w.workspace.tasks.is_idle(), timeout=TIMEOUT_MS
    )


def test_connect_runs_in_background_with_loading_state(async_window, qtbot, gate):
    w = async_window
    w.ui.connectButton.click()

    # Returned immediately although the connection is still blocked:
    assert not w.ui.connectButton.isEnabled()
    assert "Connecting" in w.statusBar().currentMessage()

    gate.set()
    qtbot.waitUntil(lambda: w.ui.connectButton.text() == DISCONNECT_BTN, timeout=TIMEOUT_MS)
    assert w.ui.connectButton.isEnabled()
    assert w.ui.dbList.count() > 0
    qtbot.waitUntil(lambda: w.statusBar().currentMessage() == "", timeout=TIMEOUT_MS)


def test_failed_connect_reenables_button(async_window, qtbot, gate, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    monkeypatch.setattr(redis_handler, "open_redis_session", lambda connection: None)

    async_window.ui.connectButton.click()
    qtbot.waitUntil(lambda: bool(warnings), timeout=TIMEOUT_MS)

    assert async_window.ui.connectButton.isEnabled()
    assert async_window.ui.connectButton.text() == CONNECT_BTN


def test_keys_load_in_background(async_window, qtbot, gate, fake_redis):
    fake_redis.mset({"a": 1, "b": 2})
    _connect(async_window, qtbot, gate)
    qtbot.waitUntil(lambda: sorted(key_list(async_window)) == ["a", "b"], timeout=TIMEOUT_MS)


def test_slow_earlier_key_click_does_not_overwrite_later_one(async_window, qtbot, gate, fake_redis, monkeypatch):
    fake_redis.set("slow", "SLOW")
    fake_redis.set("fast", "FAST")
    _connect(async_window, qtbot, gate)
    qtbot.waitUntil(lambda: len(key_list(async_window)) == 2, timeout=TIMEOUT_MS)

    release_slow = threading.Event()
    real_load = content_loader.load_content

    def load(r, key, **kw):
        if key == b"slow":
            release_slow.wait(TIMEOUT_MS / 1000)
        return real_load(r, key, **kw)

    monkeypatch.setattr(content_panel, "load_content", load)
    open_key(async_window, "slow")
    open_key(async_window, "fast")
    qtbot.waitUntil(lambda: async_window.ui.contentStrEdit.toPlainText() == "FAST", timeout=TIMEOUT_MS)
    release_slow.set()
    qtbot.waitUntil(async_window.workspace.tasks.is_idle, timeout=TIMEOUT_MS)

    assert async_window.ui.contentStrEdit.toPlainText() == "FAST"


def test_content_load_error_is_reported(async_window, qtbot, gate, fake_redis, monkeypatch):
    fake_redis.set("k", "v")
    _connect(async_window, qtbot, gate)
    qtbot.waitUntil(lambda: key_list(async_window) == ["k"], timeout=TIMEOUT_MS)
    fake_redis.delete("k")  # vanished between listing and clicking
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))

    open_key(async_window, "k")
    qtbot.waitUntil(lambda: bool(warnings), timeout=TIMEOUT_MS)

    assert "no longer exists" in warnings[0]


def test_closing_window_drops_in_flight_connect_and_closes_it(async_window, qtbot, gate, opened):
    async_window.ui.connectButton.click()
    async_window.close()
    gate.set()
    qtbot.waitUntil(async_window.workspace.tasks.is_idle, timeout=TIMEOUT_MS)

    # The late connection must not resurrect a session on a closed window, nor leak.
    assert async_window.workspace.sessions == {}
    assert len(opened) == 1 and opened[0].closed
