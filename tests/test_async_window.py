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

    def refuse(connection):
        raise redis_handler.ConnectError("Can not connect to 127.0.0.1:6379: refused")

    monkeypatch.setattr(redis_handler, "open_redis_session", refuse)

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


def test_content_arriving_after_a_db_switch_is_dropped(async_window, qtbot, gate, fake_redis, monkeypatch):
    fake_redis.set("k", "db0 value")
    _connect(async_window, qtbot, gate)
    qtbot.waitUntil(lambda: key_list(async_window) == ["k"], timeout=TIMEOUT_MS)
    release = threading.Event()
    monkeypatch.setattr(content_panel, "load_content", _gated(release, content_loader.load_content))

    open_key(async_window, "k")
    async_window.ui.dbList.activated.emit(1)
    release.set()
    qtbot.waitUntil(async_window.workspace.tasks.is_idle, timeout=TIMEOUT_MS)

    assert async_window.content.shown_key is None  # else Save would write db 0's value into db 1
    assert async_window.ui.contentStrEdit.toPlainText() == ""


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


# --- writes ---------------------------------------------------------------------------------


def _gated(event, fn):
    def wrapper(*args, **kwargs):
        event.wait(TIMEOUT_MS / 1000)
        return fn(*args, **kwargs)

    return wrapper


def _connected_with(w, qtbot, gate, keys):
    _connect(w, qtbot, gate)
    qtbot.waitUntil(lambda: sorted(key_list(w)) == sorted(keys), timeout=TIMEOUT_MS)


def _rename_in_list(w, key, new_name):
    model = w.ui.keyList.model()
    index = model.index(key_list(w).index(key), 0)
    w.keys.begin_rename(index)
    model.setData(index, new_name)
    return index


def test_rename_runs_in_background(async_window, qtbot, gate, fake_redis, monkeypatch):
    w = async_window
    fake_redis.set("old", "v")
    _connected_with(w, qtbot, gate, ["old"])
    release = threading.Event()
    monkeypatch.setattr(fake_redis, "renamenx", _gated(release, fake_redis.renamenx))

    index = _rename_in_list(w, "old", "new")

    assert w.statusBar().currentMessage() == "Saving…"  # returned before Redis answered
    assert fake_redis.exists("old")
    release.set()
    qtbot.waitUntil(w.workspace.tasks.is_idle, timeout=TIMEOUT_MS)
    assert fake_redis.get("new") == b"v"
    assert index.data(content_panel.RAW_ROLE) == b"new"
    assert w.statusBar().currentMessage() == ""


def test_late_rename_result_after_reload_touches_nothing(async_window, qtbot, gate, fake_redis, monkeypatch):
    w = async_window
    fake_redis.mset({"old": 1, "taken": 2})
    _connected_with(w, qtbot, gate, ["old", "taken"])
    release = threading.Event()
    monkeypatch.setattr(fake_redis, "renamenx", _gated(release, fake_redis.renamenx))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))

    _rename_in_list(w, "old", "taken")
    w.keys.search()  # list reloaded while the rename is in flight
    qtbot.waitUntil(lambda: sorted(key_list(w)) == ["old", "taken"], timeout=TIMEOUT_MS)
    release.set()
    qtbot.waitUntil(w.workspace.tasks.is_idle, timeout=TIMEOUT_MS)

    assert warnings and "already exists" in warnings[0]
    assert sorted(key_list(w)) == ["old", "taken"]  # the reloaded rows were not rewritten


def test_late_cell_revert_is_not_taken_for_another_edit(async_window, qtbot, gate, fake_redis, monkeypatch):
    w = async_window
    fake_redis.hset("h", mapping={"a": "1", "b": "2"})
    _connected_with(w, qtbot, gate, ["h"])
    open_key(w, "h")
    qtbot.waitUntil(lambda: w.ui.contentTable.model().rowCount() == 2, timeout=TIMEOUT_MS)
    handler = type(content_panel.get_handler("hash"))
    release = threading.Event()
    edits = []
    real_edit = handler.edit_cell

    def gated_edit(self, r, key, row, column, text, old_row):
        edits.append(text)
        release.wait(TIMEOUT_MS / 1000)
        return real_edit(self, r, key, row, column, text, old_row)

    monkeypatch.setattr(handler, "edit_cell", gated_edit)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    model = w.ui.contentTable.model()
    rows = {model.index(r, 0).data(): r for r in range(2)}
    field_a = model.index(rows["a"], 0)
    w.content.begin_edit(field_a)
    model.setData(field_a, "b")  # renaming field a onto b fails with NameTakenError, later
    w.content.begin_edit(model.index(rows["b"], 1))  # the user starts editing another cell meanwhile

    release.set()
    qtbot.waitUntil(w.workspace.tasks.is_idle, timeout=TIMEOUT_MS)

    assert field_a.data() == "a"  # reverted
    assert edits == ["b"]  # the revert itself was not sent to Redis as an edit of the other cell
    assert fake_redis.hgetall("h") == {b"a": b"1", b"b": b"2"}


def test_save_reports_completion(async_window, qtbot, gate, fake_redis):
    w = async_window
    fake_redis.set("s", "old")
    _connected_with(w, qtbot, gate, ["s"])
    open_key(w, "s")
    qtbot.waitUntil(lambda: w.ui.contentStrEdit.toPlainText() == "old", timeout=TIMEOUT_MS)
    w.ui.contentStrEdit.setPlainText("new")

    w.ui.saveContentButton.click()
    qtbot.waitUntil(w.workspace.tasks.is_idle, timeout=TIMEOUT_MS)

    assert fake_redis.get("s") == b"new"
    assert w.statusBar().currentMessage() == "Saved"


def test_failed_write_is_reported(async_window, qtbot, gate, fake_redis, monkeypatch):
    w = async_window
    fake_redis.set("k", 1)
    _connected_with(w, qtbot, gate, ["k"])
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))

    def boom(*keys):
        raise redis_handler.redis.ConnectionError("gone")

    monkeypatch.setattr(fake_redis, "delete", boom)
    w.ui.keyList.setCurrentIndex(w.ui.keyList.model().index(0, 0))
    w.keys.delete_selected()
    qtbot.waitUntil(lambda: bool(warnings), timeout=TIMEOUT_MS)

    assert "Redis error: gone" in warnings[0]
    assert w.statusBar().currentMessage() == ""


def test_quitting_during_connect_still_closes_the_connection(async_window, qtbot, gate, opened):
    """Cmd+Q: after aboutToQuit the event loop is gone, so the late connection must be closed off it."""
    async_window.ui.connectButton.click()

    async_window.shutdown(wait_ms=0)  # what aboutToQuit runs
    gate.set()
    async_window.workspace.tasks._pool.waitForDone(TIMEOUT_MS)  # no event processing from here on

    assert len(opened) == 1 and opened[0].closed
    assert async_window.workspace.sessions == {}


def test_app_quit_shuts_the_runner_down(qtbot, qapp, db, monkeypatch):
    calls = []
    w = mw.MainWindow(app=qapp, tasks=TaskRunner())
    qtbot.addWidget(w)
    monkeypatch.setattr(w, "shutdown", lambda wait_ms=None: calls.append(wait_ms))
    w._on_app_quit()
    assert calls == [mw.SHUTDOWN_WAIT_MS]
