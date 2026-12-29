"""Finding a saved connection by typing part of its name, and cloning one."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from common.constant import CONNECT_BTN, DISCONNECT_BTN
from core import database_handler as dbh
from dialog import add_or_edit_connection_dialog as conn_dlg
from tests.conftest import make_connection
from window import main_window as mw
from window.task_runner import TaskRunner

NAMES = ["shop staging", "shop production", "blog Production"]


@pytest.fixture
def saved(qtbot, db, opened_sessions):
    """A visible window with several saved connections, the first one connected."""
    for name in NAMES:
        dbh.add_or_edit_connections(make_connection(name=name), create=True)
    w = mw.MainWindow(tasks=TaskRunner(inline=True))
    qtbot.addWidget(w)
    w.show()
    w.ui.connectButton.click()
    return w


def _open(w, text: str = ""):
    """Open the connection list as a click does, and type ``text`` in its search box."""
    combo = w.ui.connectionList
    QTest.mouseClick(combo, Qt.MouseButton.LeftButton)
    assert combo.popup.isVisible()
    QTest.keyClicks(combo.search, text)
    return combo


def _shown(combo) -> list[str]:
    model = combo.matches.model()
    return [model.index(row, 0).data() for row in range(model.rowCount())]


def _press(combo, *keys) -> None:
    for key in keys:
        QTest.keyClick(combo.search, key)


# --- find -----------------------------------------------------------------------------------


def test_opening_lists_every_connection_with_the_selected_one_highlighted(saved):
    saved.ui.connectionList.setCurrentIndex(1)
    combo = _open(saved)
    assert len(_shown(combo)) == len(NAMES)
    assert combo.matches.currentIndex().data() == "shop production"


def test_typing_lists_matches_anywhere_in_the_name_ignoring_case(saved):
    combo = _open(saved, "PROD")
    assert _shown(combo) == ["shop production", "blog Production"]
    assert combo.currentIndex() == 0  # nothing is switched while typing
    assert saved.ui.connectButton.text() == DISCONNECT_BTN


def test_return_picks_the_first_match(saved):
    combo = _open(saved, "prod")
    _press(combo, Qt.Key.Key_Return)

    assert combo.currentIndex() == 1
    assert not combo.popup.isVisible()
    assert saved.workspace.connection_id is None  # selected, not connected yet
    assert saved.ui.connectButton.text() == CONNECT_BTN


def test_arrow_keys_choose_another_match(saved):
    combo = _open(saved, "prod")
    _press(combo, Qt.Key.Key_Down, Qt.Key.Key_Return)
    assert combo.currentIndex() == 2


def test_clicking_a_match_picks_it(saved):
    combo = _open(saved, "prod")
    place = combo.matches.visualRect(combo.matches.model().index(1, 0)).center()
    QTest.mouseClick(combo.matches.viewport(), Qt.MouseButton.LeftButton, pos=place)
    assert combo.currentIndex() == 2
    assert not combo.popup.isVisible()


def test_no_match_changes_nothing(saved):
    combo = _open(saved, "nope")
    _press(combo, Qt.Key.Key_Return)
    assert _shown(combo) == []
    assert combo.popup.isVisible()  # left open to correct the text
    assert combo.currentIndex() == 0
    assert saved.workspace.connection_id is not None


def test_escape_closes_and_the_next_opening_starts_afresh(saved):
    combo = _open(saved, "prod")
    _press(combo, Qt.Key.Key_Escape)
    assert not combo.popup.isVisible()
    assert combo.currentIndex() == 0

    _open(saved)
    assert combo.search.text() == ""
    assert len(_shown(combo)) == len(NAMES)


def test_picking_the_shown_connection_does_not_reload_it(saved):
    reloads = []
    saved.connections.db_changed.connect(lambda: reloads.append(1))
    _press(_open(saved, "staging"), Qt.Key.Key_Return)
    assert reloads == []


def test_connections_with_the_same_name_are_told_apart(saved):
    dbh.add_or_edit_connections(make_connection(name="shop staging"), create=True)
    newest = dbh.get_connections()[-1]
    saved.ui.connectionList.addItem(newest.name, newest.id)
    combo = _open(saved, "staging")
    _press(combo, Qt.Key.Key_Down, Qt.Key.Key_Return)
    assert combo.currentData() == newest.id


# --- clone ----------------------------------------------------------------------------------


@pytest.fixture
def boxes(monkeypatch):
    for name in ("information", "warning"):
        monkeypatch.setattr(conn_dlg.QMessageBox, name, lambda *a, **k: None)


def _clone(w, monkeypatch, use) -> None:
    monkeypatch.setattr(conn_dlg.AddOrEditConnectionDialog, "exec", use)
    w.ui.cloneButton.click()


def test_clone_saves_a_copy_with_every_setting(saved, monkeypatch, boxes):
    source = dbh.get_connections()[0]
    settings = {
        "host": "10.1.1.1",
        "port": 7000,
        "username": "u",
        "password": "p",
        "ssh": True,
        "ssl": True,
        "sentinel": True,
        "cluster": True,
        "readonly": True,
        "ssh_host": "bastion",
        "ssh_port": "2222",
        "ssh_username": "su",
        "ssh_password": "sp",
        "ssh_private_key": "/k",
        "ssh_passphrase": "pp",
        "ssh_timeout": 9,
        "ssl_public_key": "/pub",
        "ssl_private_key": "/priv",
        "ssl_authority": "/ca",
        "sentinel_master_group_name": "group",
        "sentinel_redis_node_password": "np",
    }
    columns = {column.name for column in dbh.Connection.__table__.columns}
    assert set(settings) == columns - {"id", "name"}  # a new column must be cloned too
    for name, value in settings.items():
        setattr(source, name, value)
    dbh.add_or_edit_connections(source)

    _clone(saved, monkeypatch, lambda dialog: dialog.save_connection_clicked())

    copy = dbh.get_connections()[-1]
    assert copy.id != source.id
    assert (source.name, copy.name) == ("shop staging", "shop staging (copy)")
    assert {name: getattr(copy, name) for name in settings} == settings
    shown = saved.ui.connectionList
    assert (shown.itemText(shown.count() - 1), shown.itemData(shown.count() - 1)) == (copy.name, copy.id)


def test_clone_copies_the_selected_connection(saved, monkeypatch, boxes):
    saved.ui.connectionList.setCurrentIndex(2)
    _clone(saved, monkeypatch, lambda dialog: dialog.save_connection_clicked())
    assert dbh.get_connections()[-1].name == "blog Production (copy)"


def test_cancelling_a_clone_saves_nothing(saved, monkeypatch):
    _clone(saved, monkeypatch, lambda dialog: dialog.reject())
    assert [c.name for c in dbh.get_connections()] == NAMES
    assert saved.ui.connectionList.count() == len(NAMES)
