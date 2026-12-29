"""Selecting several keys and deleting them in one go."""

import threading

import pytest
import redis
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from core import key_writer
from core.key_writer import delete_keys
from tests.conftest import FakeRedis, key_index, key_list, open_key
from window import feedback, key_panel
from window.task_runner import TaskRunner


@pytest.fixture(autouse=True)
def warnings(monkeypatch) -> list[str]:
    shown = []
    monkeypatch.setattr(feedback, "warn", lambda _window, message: shown.append(message))
    return shown


@pytest.fixture
def confirm(monkeypatch):
    """Answers the confirmation: set confirm.answer; the questions asked are in confirm.asked."""

    class Confirm:
        answer = True

        def __init__(self):
            self.asked = []

        def __call__(self, _window, message):
            self.asked.append(message)
            return self.answer

    double = Confirm()
    monkeypatch.setattr(feedback, "confirm", double)
    return double


@pytest.fixture
def menus(monkeypatch) -> list[list[str]]:
    shown = []

    def record(menu, *args):
        shown.append([action.text() for action in menu.actions()])

    monkeypatch.setattr(key_panel, "QMenu", type("Menu", (key_panel.QMenu,), {"exec": record}))
    return shown


def _load(w, r, *keys) -> None:
    r.mset(dict.fromkeys(keys, "v"))
    w.keys.search()
    w.ui.expandAllButton.click()


def _select(w, *indexes) -> None:
    selection = w.ui.keyList.selectionModel()
    selection.clear()
    for index in indexes:
        selection.select(index, QItemSelectionModel.SelectionFlag.Select)


def _select_keys(w, *keys) -> None:
    _select(w, *(key_index(w, key) for key in keys))


# --- the write --------------------------------------------------------------------------------


def test_delete_keys_works_in_batches_and_counts(fake_redis, monkeypatch):
    monkeypatch.setattr(key_writer, "DELETE_BATCH_SIZE", 2)
    keys = [f"k{i}".encode() for i in range(5)]
    fake_redis.mset(dict.fromkeys([*keys, b"kept"], 1))
    fake_redis.delete("k0")  # expired meanwhile

    assert delete_keys(fake_redis, keys) == 4
    assert fake_redis.keys() == [b"kept"]


# --- selecting --------------------------------------------------------------------------------


def test_clicks_with_modifiers_extend_the_selection_without_opening_keys(connected, fake_redis):
    _load(connected, fake_redis, "a", "b", "c", "d")
    connected.show()
    view = connected.ui.keyList

    def click(key, modifier=Qt.KeyboardModifier.NoModifier):
        center = view.visualRect(key_index(connected, key)).center()
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, modifier, center)

    click("a")
    click("c", Qt.KeyboardModifier.ShiftModifier)
    assert connected.keys.selected_keys() == [b"a", b"b", b"c"]
    click("d", Qt.KeyboardModifier.ControlModifier)
    assert connected.keys.selected_keys() == [b"a", b"b", b"c", b"d"]
    assert connected.content.shown_key["key"] == b"a"

    click("b")
    assert connected.keys.selected_keys() == [b"b"]
    assert connected.content.shown_key["key"] == b"b"


@pytest.mark.parametrize(("button", "confirmed"), [("Yes", True), ("No", False), ("NoButton", False)])
def test_confirmation_defaults_to_no(window, monkeypatch, button, confirmed):
    buttons = QMessageBox.StandardButton
    asked = []

    def question(_parent, _title, _text, _choices, default):
        asked.append(default)
        return getattr(buttons, button)

    monkeypatch.setattr(QMessageBox, "question", question)
    assert feedback.confirm(window, "Delete?") is confirmed
    assert asked == [buttons.No]


# --- deleting ---------------------------------------------------------------------------------


def test_selected_keys_are_deleted_after_confirmation(connected, fake_redis, confirm):
    _load(connected, fake_redis, "a:1", "a:2", "b:1", "c")
    _select_keys(connected, "a:1", "a:2", "c")

    connected.keys.delete_selected()

    assert fake_redis.keys() == [b"b:1"]
    assert key_list(connected) == ["b:1"]
    assert connected.ui.keyList.model().rowCount() == 1  # the emptied folder is gone too
    assert len(confirm.asked) == 1
    assert "3 keys" in confirm.asked[0]
    assert all(name in confirm.asked[0] for name in ("a:1", "a:2", "c"))


def test_declining_deletes_nothing(connected, fake_redis, confirm):
    confirm.answer = False
    _load(connected, fake_redis, "a", "b")
    _select_keys(connected, "a", "b")

    connected.keys.delete_selected()

    assert sorted(fake_redis.keys()) == [b"a", b"b"]
    assert key_list(connected) == ["a", "b"]


def test_a_long_selection_is_summarised(connected, fake_redis, confirm):
    names = [f"k{i:02}" for i in range(50)]
    _load(connected, fake_redis, *names)
    _select_keys(connected, *names)

    connected.keys.delete_selected()

    assert "50 keys" in confirm.asked[0]
    assert "and 40 more" in confirm.asked[0]
    assert "k49" not in confirm.asked[0]
    assert fake_redis.dbsize() == 0


def test_selected_folders_are_left_out(connected, fake_redis, confirm, menus):
    """A folder may hold keys that are not loaded: only keys selected themselves are deleted."""
    _load(connected, fake_redis, "a:1", "b")
    folder = key_index(connected, "a:1").parent()
    _select(connected, folder, key_index(connected, "b"))

    connected.ui.keyList.customContextMenuRequested.emit(connected.rect().topLeft())
    connected.keys.delete_selected()

    assert menus == [["delete"]]
    assert fake_redis.keys() == [b"a:1"]


def test_menu_says_how_many_keys(connected, fake_redis, menus):
    _load(connected, fake_redis, "a", "b")
    _select_keys(connected, "a", "b")
    connected.ui.keyList.customContextMenuRequested.emit(connected.rect().topLeft())
    assert menus == [["delete 2 keys"]]


def test_loaded_pages_stay_and_nothing_is_selected_afterwards(connected, fake_redis, confirm):
    names = [f"k{i:03}" for i in range(150)]
    _load(connected, fake_redis, *names)
    connected.ui.loadMoreKeyButton.click()
    _select_keys(connected, "k000", "k149")

    connected.keys.delete_selected()

    assert key_list(connected) == names[1:-1]
    assert connected.keys.selected_keys() == []  # else a second delete would hit a neighbour
    assert not connected.ui.keyList.currentIndex().isValid()


def test_deleting_in_the_flat_list(connected, fake_redis, confirm):
    _load(connected, fake_redis, "a:1", "a:2", "b")
    connected.ui.treeCheckBox.click()
    _select_keys(connected, "a:1", "b")
    connected.keys.delete_selected()
    assert key_list(connected) == ["a:2"]


def test_deleting_the_open_key_closes_it(connected, fake_redis, confirm):
    """Else Save would bring the deleted key back."""
    _load(connected, fake_redis, "a", "b", "c")
    open_key(connected, "a")
    _select_keys(connected, "b", "c")
    connected.keys.delete_selected()
    assert connected.content.shown_key["key"] == b"a"

    _select_keys(connected, "a")
    connected.keys.delete_selected()
    assert connected.content.shown_key is None
    connected.ui.saveContentButton.click()
    assert fake_redis.keys() == []


def test_a_failure_midway_reloads_the_list(connected, fake_redis, confirm, monkeypatch, warnings):
    monkeypatch.setattr(key_writer, "DELETE_BATCH_SIZE", 1)
    _load(connected, fake_redis, "a", "b")
    _select_keys(connected, "a", "b")
    real_delete = fake_redis.delete

    def delete(key):
        if key == b"b":
            raise redis.ConnectionError("gone")
        return real_delete(key)

    monkeypatch.setattr(fake_redis, "delete", delete)
    connected.keys.delete_selected()

    assert warnings == ["Redis error: gone"]
    assert key_list(connected) == ["b"]


def test_result_arriving_after_a_db_switch_touches_nothing(connected, fake_redis, fake_server, qtbot, monkeypatch):
    other = FakeRedis(server=fake_server, db=1)
    other.set("k", "other db")
    _load(connected, fake_redis, "k")
    release = threading.Event()
    monkeypatch.setattr(key_panel, "delete_keys", lambda r, keys: release.wait(5) and delete_keys(r, keys))
    inline, connected.workspace.tasks = connected.workspace.tasks, TaskRunner(connected)
    slow = connected.workspace.tasks
    _select_keys(connected, "k")
    connected.keys.delete_selected()

    connected.workspace.tasks = inline
    connected.ui.dbList.activated.emit(1)
    open_key(connected, "k")
    release.set()
    qtbot.waitUntil(slow.is_idle, timeout=5000)

    assert fake_redis.keys() == []
    assert key_list(connected) == ["k"]
    assert connected.content.shown_key["key"] == b"k"
    assert other.get("k") == b"other db"
