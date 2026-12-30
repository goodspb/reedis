"""Characterisation tests for MainWindow + the per-type data handlers.

They pin today's behaviour so the PySide6 / redis-py upgrades in stage 1 have a safety net.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from common.constant import CONNECT_BTN, CONNECTED_LABEL, DISCONNECT_BTN
from core import database_handler as dbh
from core import redis_handler
from tests.conftest import FAKE_DB_COUNT, key_list, make_connection, open_key, table_rows
from window import main_window as mw
from window.task_runner import TaskRunner

STACK_INFO, STACK_STRING, STACK_TABLE = 0, 1, 2


# --- connection lifecycle -------------------------------------------------------------------


def test_connection_list_loaded_from_db(window):
    assert window.ui.connectionList.count() == 1
    assert window.ui.connectionList.itemText(0) == "local"


def test_connect_populates_dbs_and_info(connected, fake_redis):
    ui = connected.ui
    assert ui.connectButton.text() == DISCONNECT_BTN
    assert ui.connectionList.itemText(0) == "local" + CONNECTED_LABEL
    assert ui.dbList.count() == FAKE_DB_COUNT
    assert ui.infoTable.model().rowCount() > 0
    assert not ui.editButton.isEnabled()


def test_db_list_shows_key_counts(window, fake_redis):
    fake_redis.mset({"a": 1, "b": 2})
    window.connections.toggle()
    assert window.ui.dbList.itemText(0) == "db0 (2)"
    assert window.ui.dbList.itemText(1) == "db1 (0)"


def test_disconnect_clears_state(connected):
    connected.connections.toggle()

    ui = connected.ui
    assert ui.connectButton.text() == CONNECT_BTN
    assert ui.connectionList.itemText(0) == "local"
    assert ui.dbList.count() == 0
    assert connected.workspace.connection_id is None
    assert connected.workspace.sessions == {}


def select_connection(w, index: int):
    """Pick a connection like a user does: setCurrentIndex alone does not emit `activated`."""
    w.ui.connectionList.setCurrentIndex(index)
    w.ui.connectionList.activated.emit(index)


def test_disconnect_closes_session(connected, opened_sessions):
    connected.connections.toggle()

    assert opened_sessions[0].closed


def test_reconnect_opens_fresh_session(connected, opened_sessions):
    connected.connections.toggle()
    connected.connections.toggle()

    assert len(opened_sessions) == 2
    assert opened_sessions[0].closed
    assert not opened_sessions[1].closed
    assert connected.ui.connectButton.text() == DISCONNECT_BTN


def test_closing_window_closes_all_sessions(qtbot, db, opened_sessions):
    for name in ("a", "b"):
        dbh.add_or_edit_connections(make_connection(name=name), create=True)
    w = mw.MainWindow(tasks=TaskRunner(inline=True))
    qtbot.addWidget(w)
    for index in range(2):
        select_connection(w, index)
        w.connections.toggle()

    w.close()

    assert len(opened_sessions) == 2
    assert all(s.closed for s in opened_sessions)
    assert w.workspace.sessions == {}


def test_app_quit_closes_all_sessions(qtbot, qapp, db, opened_sessions):
    """Cmd+Q / app.quit() may bypass closeEvent; aboutToQuit must still release everything."""
    dbh.add_or_edit_connections(make_connection(name="a"), create=True)
    w = mw.MainWindow(app=qapp, tasks=TaskRunner(inline=True))
    qtbot.addWidget(w)
    w.connections.toggle()

    qapp.aboutToQuit.emit()

    assert opened_sessions[0].closed
    assert w.workspace.sessions == {}


def test_disconnect_one_keeps_other_open(qtbot, db, opened_sessions):
    for name in ("a", "b"):
        dbh.add_or_edit_connections(make_connection(name=name), create=True)
    w = mw.MainWindow(tasks=TaskRunner(inline=True))
    qtbot.addWidget(w)
    for index in range(2):
        select_connection(w, index)
        w.connections.toggle()

    select_connection(w, 0)
    w.connections.toggle()

    assert [s.closed for s in opened_sessions] == [True, False]


def test_connect_failure_shows_the_reason(window, monkeypatch):
    def refuse(conn):
        raise redis_handler.ConnectError("Can not connect to 127.0.0.1:6379: invalid password")

    monkeypatch.setattr(redis_handler, "open_redis_session", refuse)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))

    window.connections.toggle()

    assert warnings == ["Can not connect to 127.0.0.1:6379: invalid password"]
    assert window.ui.connectButton.text() == CONNECT_BTN


def test_info_search_filters_rows(connected):
    connected.ui.infoSearchLineEdit.setText("redis_version")
    model = connected.ui.infoTable.model()
    assert [model.data(model.index(r, 0)) for r in range(model.rowCount())] == ["redis_version"]


# --- key browser ----------------------------------------------------------------------------


def test_key_search_filters(connected, fake_redis):
    fake_redis.mset({"user:1": 1, "user:2": 2, "order:1": 3})
    connected.ui.searchInput.setText("user")
    connected.keys.search()
    assert sorted(key_list(connected)) == ["user:1", "user:2"]


def test_load_more_keys_disables_at_end(connected, fake_redis):
    fake_redis.mset({f"k{i}": i for i in range(250)})
    connected.keys.search()
    while connected.ui.loadMoreKeyButton.isEnabled():
        connected.keys.load_more()
    assert len(set(key_list(connected))) == 250


def test_key_delete(connected, fake_redis):
    fake_redis.set("gone", 1)
    connected.keys.search()
    connected.ui.keyList.setCurrentIndex(connected.ui.keyList.model().index(0, 0))

    connected.keys.delete_selected()

    assert not fake_redis.exists("gone")
    assert key_list(connected) == []


def test_key_rename(connected, fake_redis):
    fake_redis.set("old", "v")
    connected.keys.search()
    index = connected.ui.keyList.model().index(0, 0)

    connected.keys.begin_rename(index)
    connected.ui.keyList.model().setData(index, "new")

    assert fake_redis.get("new") == b"v"
    assert not fake_redis.exists("old")


# --- content per data type ------------------------------------------------------------------


def test_string_raw(connected, fake_redis):
    fake_redis.set("s", "hello")
    connected.keys.search()
    open_key(connected, "s")

    assert connected.ui.typeShowInput.text() == "string"
    assert connected.ui.stackedContents.currentIndex() == STACK_STRING
    assert connected.ui.contentStrEdit.toPlainText() == "hello"
    assert connected.ui.ttlShowEditInput.text() == "-1"


def test_string_json_pretty_print(connected, fake_redis):
    fake_redis.set("j", '{"a":1}')
    connected.keys.search()
    connected.ui.contentTypeList.setCurrentText("JSON")
    open_key(connected, "j")
    assert connected.ui.contentStrEdit.toPlainText() == '{\n    "a": 1\n}'


def test_save_string_with_ttl(connected, fake_redis):
    fake_redis.set("s", "old")
    connected.keys.search()
    open_key(connected, "s")
    connected.ui.contentStrEdit.setPlainText("new")
    connected.ui.ttlShowEditInput.setText("100")

    connected.content.save()

    assert fake_redis.get("s") == b"new"
    assert 0 < fake_redis.ttl("s") <= 100


def test_save_rejects_non_numeric_ttl(connected, fake_redis, monkeypatch):
    fake_redis.set("s", "v")
    connected.keys.search()
    open_key(connected, "s")
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a))
    connected.ui.ttlShowEditInput.setText("abc")

    connected.content.save()

    assert warnings


def test_save_persist_on_non_string(connected, fake_redis):
    fake_redis.rpush("l", "a")
    fake_redis.expire("l", 500)
    connected.keys.search()
    open_key(connected, "l")
    connected.ui.ttlShowEditInput.setText("-1")

    connected.content.save()

    assert fake_redis.ttl("l") == -1


def test_list_content_and_delete(connected, fake_redis):
    fake_redis.rpush("l", "a", "b")
    connected.keys.search()
    open_key(connected, "l")
    assert connected.ui.stackedContents.currentIndex() == STACK_TABLE
    assert table_rows(connected) == [["a"], ["b"]]

    connected.ui.contentTable.setCurrentIndex(connected.ui.contentTable.model().index(1, 0))
    connected.content.delete_current_row()

    assert fake_redis.lrange("l", 0, -1) == [b"a"]


def test_list_edit(connected, fake_redis):
    fake_redis.rpush("l", "a", "b")
    connected.keys.search()
    open_key(connected, "l")
    index = connected.ui.contentTable.model().index(1, 0)

    connected.content.begin_edit(index)
    connected.ui.contentTable.model().setData(index, "B")

    assert fake_redis.lrange("l", 0, -1) == [b"a", b"B"]


def test_list_pagination(connected, fake_redis):
    fake_redis.rpush("l", *[str(i) for i in range(150)])
    connected.keys.search()
    open_key(connected, "l")
    assert len(table_rows(connected)) == 100
    connected.content.load_more()
    assert len(table_rows(connected)) == 150
    assert not connected.ui.loadMoreContentButton.isEnabled()


def test_hash_content_edit_and_delete(connected, fake_redis):
    fake_redis.hset("h", mapping={"f1": "v1"})
    connected.keys.search()
    open_key(connected, "h")
    assert table_rows(connected) == [["f1", "v1"]]

    model = connected.ui.contentTable.model()
    value_index = model.index(0, 1)
    connected.content.begin_edit(value_index)
    model.setData(value_index, "v2")
    assert fake_redis.hget("h", "f1") == b"v2"

    field_index = model.index(0, 0)
    connected.content.begin_edit(field_index)
    model.setData(field_index, "f2")
    assert fake_redis.hgetall("h") == {b"f2": b"v2"}

    connected.ui.contentTable.setCurrentIndex(connected.ui.contentTable.model().index(0, 0))
    connected.content.delete_current_row()
    assert not fake_redis.exists("h")


def test_set_content_edit_and_delete(connected, fake_redis):
    fake_redis.sadd("st", "m1")
    connected.keys.search()
    open_key(connected, "st")
    assert table_rows(connected) == [["m1"]]

    index = connected.ui.contentTable.model().index(0, 0)
    connected.content.begin_edit(index)
    connected.ui.contentTable.model().setData(index, "m2")
    assert fake_redis.smembers("st") == {b"m2"}

    connected.ui.contentTable.setCurrentIndex(connected.ui.contentTable.model().index(0, 0))
    connected.content.delete_current_row()
    assert not fake_redis.exists("st")


def test_zset_content_edit_and_delete(connected, fake_redis):
    fake_redis.zadd("z", {"m": 1.5})
    connected.keys.search()
    open_key(connected, "z")
    assert table_rows(connected) == [["m", 1.5]]

    model = connected.ui.contentTable.model()
    score_index = model.index(0, 1)
    connected.content.begin_edit(score_index)
    model.setData(score_index, 3.0)
    assert fake_redis.zscore("z", "m") == 3.0

    connected.ui.contentTable.setCurrentIndex(model.index(0, 0))
    connected.content.delete_current_row()
    assert not fake_redis.exists("z")


def test_stream_content_and_delete(connected, fake_redis):
    stream_id = fake_redis.xadd("x", {"k": "v"}).decode()
    connected.keys.search()
    connected.ui.minLineEdit.setText("-")
    connected.ui.maxLineEdit.setText("+")
    open_key(connected, "x")

    assert table_rows(connected) == [[stream_id, '{"k": "v"}']]
    item = connected.ui.contentTable.model().item(0, 1)
    assert not item.flags() & Qt.ItemFlag.ItemIsEditable

    connected.ui.contentTable.setCurrentIndex(connected.ui.contentTable.model().index(0, 0))
    connected.content.delete_current_row()
    assert fake_redis.xlen("x") == 0


def test_copy_cell_to_clipboard(connected, fake_redis, qapp):
    fake_redis.rpush("l", "copied")
    connected.app = qapp
    connected.keys.search()
    open_key(connected, "l")
    connected.ui.contentTable.setCurrentIndex(connected.ui.contentTable.model().index(0, 0))

    connected.content.copy_current_cell()

    assert qapp.clipboard().text() == "copied"


def test_unsupported_type_shows_warning(connected, fake_redis, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))

    connected.content.load(b"doc", "ReJSON-RL")

    assert warnings == ["Redis type 'ReJSON-RL' is not supported"]


def test_selecting_a_db_uses_a_client_bound_to_it(connected, fake_server):
    """SELECT on a pooled client only switches one connection; each db needs its own client."""
    from tests.conftest import FakeRedis

    FakeRedis(server=fake_server, db=3).set("only-in-db3", 1)

    connected.ui.dbList.setCurrentIndex(3)
    connected.connections.select_db(3)

    assert key_list(connected) == ["only-in-db3"]
    open_key(connected, "only-in-db3")
    assert connected.ui.contentStrEdit.toPlainText() == "1"


def test_info_search_filters_cached_info(connected, monkeypatch):
    calls = []
    client = connected.workspace.current_redis()
    monkeypatch.setattr(client, "info", lambda *a, **k: calls.append(1) or {})

    connected.ui.infoSearchLineEdit.setText("redis")
    connected.ui.infoSearchLineEdit.setText("redis_ver")

    assert calls == []
