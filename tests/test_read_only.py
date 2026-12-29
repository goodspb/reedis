"""Read-only connections: writes are refused before they are sent, and the window offers none."""

import pytest
import redis
from PySide6.QtWidgets import QAbstractItemView

from core import database_handler as dbh
from core import redis_handler
from core.content_loader import load_content
from core.key_writer import NewMember, add_member, create_key, rename_key
from core.read_only import ReadOnlyError, ReadOnlyRedis, ReadOnlyRedisCluster
from core.redis_data_handler.redis_data_handler_factory import get_handler
from core.redis_handler import apply_ttl, get_dbs, get_keys
from dialog import add_or_edit_connection_dialog as conn_dlg
from tests.conftest import ReadOnlyFakeRedis, key_list, make_connection, open_key, table_rows
from window import content_panel, feedback, key_panel
from window import main_window as mw
from window.task_runner import TaskRunner

KEY_TYPES = ["string", "list", "hash", "set", "zset", "stream"]
NO_EDITING = QAbstractItemView.EditTrigger.NoEditTriggers


@pytest.fixture
def read_only(fake_server):
    return ReadOnlyFakeRedis(server=fake_server)


# --- the client -------------------------------------------------------------------------------


@pytest.mark.parametrize("key_type", KEY_TYPES)
def test_every_type_can_be_read(read_only, fake_redis, key_type):
    create_key(fake_redis, "k", key_type)
    assert load_content(read_only, b"k", view="Raw").key_type == key_type


def test_listing_and_describing_work(read_only, fake_redis):
    fake_redis.set("k", 1)
    assert read_only.ping()
    assert read_only.info()
    assert get_dbs(read_only) == 16
    assert get_keys(read_only)[1] == [b"k"]


@pytest.mark.parametrize(
    "write",
    [
        lambda r: create_key(r, "new", "string"),
        lambda r: rename_key(r, b"l", b"other"),
        lambda r: add_member(r, b"l", "list", NewMember("x")),
        lambda r: apply_ttl(r, b"l", 10),
        lambda r: get_handler("list").delete_row(r, b"l", 0, (b"a",)),  # writes through a pipeline
        lambda r: r.transaction(lambda pipe: pipe.delete("l")),
        lambda r: r.delete("l"),
        lambda r: r.flushall(),
        lambda r: r.eval("return redis.call('DEL', 'l')", 0),
        lambda r: r.config_set("maxmemory", 1),
        lambda r: r.execute_command("del", "l"),
        lambda r: r.execute_command("DEL l"),
        lambda r: r.execute_command("SOME.MODULE.WRITE", "l"),
        lambda r: r.client().delete("l"),
    ],
)
def test_writes_and_unknown_commands_are_refused(read_only, fake_redis, write):
    fake_redis.rpush("l", "a", "b")
    with pytest.raises(ReadOnlyError, match="read-only"):
        write(read_only)
    assert fake_redis.keys() == [b"l"]
    assert fake_redis.lrange("l", 0, -1) == [b"a", b"b"]
    assert fake_redis.ttl("l") == -1


# --- opening a read-only connection -------------------------------------------------------------


def test_plain_connection_is_read_only_on_every_db(monkeypatch):
    monkeypatch.setattr(redis.Redis, "ping", lambda self: True)
    session = redis_handler.open_redis_session(make_connection(readonly=True))
    assert session.read_only
    assert isinstance(session.client, ReadOnlyRedis)
    assert isinstance(session.client_for_db(3), ReadOnlyRedis)


def test_connection_is_writable_by_default(monkeypatch):
    monkeypatch.setattr(redis.Redis, "ping", lambda self: True)
    session = redis_handler.open_redis_session(make_connection())
    assert not session.read_only
    assert not isinstance(session.client, ReadOnlyRedis)


def test_sentinel_connection_is_read_only_on_every_db(monkeypatch):
    monkeypatch.setattr(redis.Redis, "ping", lambda self: True)
    conn = make_connection(readonly=True, sentinel=True, sentinel_master_group_name="mymaster")
    session = redis_handler.open_redis_session(conn)
    assert isinstance(session.client, ReadOnlyRedis)
    assert isinstance(session.client_for_db(3), ReadOnlyRedis)


def test_cluster_connection_is_read_only(monkeypatch):
    monkeypatch.setattr(ReadOnlyRedisCluster, "__init__", lambda self, **kwargs: None)
    monkeypatch.setattr(ReadOnlyRedisCluster, "ping", lambda self: True)
    session = redis_handler.open_redis_session(make_connection(readonly=True, cluster=True))
    assert session.read_only
    assert isinstance(session.client, redis.RedisCluster)
    with pytest.raises(ReadOnlyError):
        session.client.set("k", 1)
    with pytest.raises(ReadOnlyError):
        session.client.pipeline()


# --- the dialog -------------------------------------------------------------------------------


def test_read_only_can_be_ticked_and_is_saved(window, qtbot, monkeypatch):
    monkeypatch.setattr(conn_dlg.QMessageBox, "information", lambda *a, **k: None)
    existing = dbh.get_connections()[0]
    dialog = conn_dlg.AddOrEditConnectionDialog(connection_id=existing.id, parent=window)
    qtbot.addWidget(dialog)
    assert dialog.ui.readonlyCheckBox.isEnabled()

    dialog.ui.readonlyCheckBox.click()
    dialog.save_connection_clicked()

    assert dbh.get_connection(existing.id).readonly is True


# --- the window -------------------------------------------------------------------------------


@pytest.fixture
def ro_window(qtbot, db, opened_sessions):
    """Connected to a read-only connection (index 0); a writable one is at index 1."""
    dbh.add_or_edit_connections(make_connection(name="prod", readonly=True), create=True)
    dbh.add_or_edit_connections(make_connection(name="dev"), create=True)
    w = mw.MainWindow(tasks=TaskRunner(inline=True))
    qtbot.addWidget(w)
    w.connections.toggle()
    return w


@pytest.fixture
def menus(monkeypatch) -> list[list[str]]:
    """The action texts of every context menu the window opens."""
    shown = []

    def record(menu, *args):
        shown.append([action.text() for action in menu.actions()])

    for module in (key_panel, content_panel):
        monkeypatch.setattr(module, "QMenu", type("Menu", (module.QMenu,), {"exec": record}))
    return shown


def _write_controls_enabled(w) -> list[bool]:
    ui = w.ui
    return [
        ui.addKeyButton.isEnabled(),
        ui.addMemberButton.isEnabled(),
        ui.saveContentButton.isEnabled(),
        not ui.ttlShowEditInput.isReadOnly(),
        ui.keyList.editTriggers() != NO_EDITING,
        ui.contentTable.editTriggers() != NO_EDITING,
        w.read_only_label.isHidden(),
    ]


def test_read_only_connection_disables_every_write_control(ro_window):
    assert not any(_write_controls_enabled(ro_window))


def test_writable_connection_keeps_write_controls(connected):
    assert all(_write_controls_enabled(connected))


def test_disconnecting_restores_write_controls(ro_window):
    ro_window.connections.toggle()
    assert all(_write_controls_enabled(ro_window))


def test_switching_between_connections_follows_each_one(ro_window):
    ui = ro_window.ui
    ui.connectionList.setCurrentIndex(1)
    ro_window.connections.connection_changed(1)
    ro_window.connections.toggle()
    assert all(_write_controls_enabled(ro_window))

    ui.connectionList.setCurrentIndex(0)
    ro_window.connections.connection_changed(0)
    assert not any(_write_controls_enabled(ro_window))


def test_values_are_shown_but_not_editable(ro_window, fake_redis):
    fake_redis.set("s", "text")
    fake_redis.rpush("l", "a")
    ro_window.keys.search()

    open_key(ro_window, "s")
    assert ro_window.ui.contentStrEdit.toPlainText() == "text"
    assert ro_window.ui.contentStrEdit.isReadOnly()
    open_key(ro_window, "l")
    assert table_rows(ro_window) == [["a"]]


def test_menus_offer_no_delete(ro_window, fake_redis, menus):
    fake_redis.rpush("l", "a")
    ro_window.keys.search()
    open_key(ro_window, "l")
    point = ro_window.rect().topLeft()

    ro_window.ui.keyList.customContextMenuRequested.emit(point)
    ro_window.ui.contentTable.customContextMenuRequested.emit(point)

    assert menus == [["copy"]]


def test_menus_offer_delete_on_writable_connections(connected, fake_redis, menus):
    fake_redis.set("k", 1)
    connected.keys.search()
    connected.ui.keyList.setCurrentIndex(connected.ui.keyList.model().index(0, 0))
    point = connected.rect().topLeft()
    connected.ui.keyList.customContextMenuRequested.emit(point)
    connected.ui.contentTable.customContextMenuRequested.emit(point)
    assert menus == [["delete"], ["copy", "delete"]]


def test_a_write_that_slips_past_the_ui_is_refused_with_a_warning(ro_window, fake_redis, monkeypatch):
    warnings = []
    monkeypatch.setattr(feedback, "warn", lambda _window, message: warnings.append(message))

    ro_window.keys.create_key("new", "string")

    assert fake_redis.keys() == []
    assert key_list(ro_window) == []
    assert len(warnings) == 1
    assert warnings[0].startswith("This connection is read-only")
