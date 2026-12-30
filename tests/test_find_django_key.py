"""Finding a cached value by the key name the code passes to cache.get()."""

import threading

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox

from core import django_key
from core.django_key import find_django_keys
from dialog.find_django_key_dialog import FindDjangoKeyDialog
from tests.conftest import key_list
from window import key_panel
from window.task_runner import TaskRunner


@pytest.fixture(autouse=True)
def warnings(monkeypatch) -> list[str]:
    """What the user was warned about; a real message box would block the test."""
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: shown.append(args[2]))
    return shown


def _load(w, r, *keys) -> None:
    r.mset(dict.fromkeys(keys, "v"))
    w.keys.refresh()


# --- in Redis -------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["greeting", "user:7:name", "a*b", "a?b", "a[1]b", "a\\b", "中文", ":odd:"])
def test_finds_exactly_the_name(fake_redis, name):
    wanted = [f":1:{name}", f"shop:2:{name}"]
    others = [name, f"x{name}", f":1:x{name}", f":1:{name}x", f":1:user:2:{name}", f"shop:{name}", ":1:aXb", ":1:a1b"]
    fake_redis.mset(dict.fromkeys(wanted + others, "v"))

    cursor, keys = find_django_keys(fake_redis, name.encode())

    assert cursor == 0
    assert sorted(keys) == sorted(key.encode() for key in wanted)


# --- in the window --------------------------------------------------------------------------


def test_opens_the_only_match(connected, fake_redis):
    _load(connected, fake_redis, "shop:2:user:7:name", ":1:user:7:mail", "plain")
    connected.keys.find_django_key("user:7:name")

    assert connected.content.shown_key["key"] == b"shop:2:user:7:name"
    assert connected.keys.selected_keys() == [b"shop:2:user:7:name"]
    assert key_list(connected) == ["shop:2:user:7:name"]
    assert connected.ui.searchInput.text() == "user:7:name"
    assert not connected.ui.loadMoreKeyButton.isEnabled()


def test_lists_several_matches_to_choose_from(connected, fake_redis):
    _load(connected, fake_redis, ":1:greeting", ":2:greeting", "plain")
    connected.keys.find_django_key("greeting")

    assert key_list(connected) == [":1:greeting", ":2:greeting"]
    assert connected.content.shown_key is None


@pytest.mark.parametrize("grouped", [True, False])
def test_works_in_both_lists(connected, fake_redis, grouped):
    connected.ui.treeCheckBox.setChecked(grouped)
    _load(connected, fake_redis, ":1:a:b:c", "plain")
    connected.keys.find_django_key("a:b:c")
    assert connected.keys.selected_keys() == [b":1:a:b:c"]


def test_no_match_leaves_the_list(connected, fake_redis, warnings):
    _load(connected, fake_redis, ":1:greeting", "plain")
    connected.keys.find_django_key("nope")

    assert warnings == ["No Django cache key named 'nope' in db0."]
    assert sorted(key_list(connected)) == [":1:greeting", "plain"]
    assert connected.ui.searchInput.text() == ""


def test_clearing_the_search_box_lists_every_key_again(connected, fake_redis):
    _load(connected, fake_redis, ":1:greeting", "plain")
    connected.keys.find_django_key("greeting")
    connected.ui.searchInput.clear()
    assert sorted(key_list(connected)) == [":1:greeting", "plain"]


def test_an_earlier_filter_does_not_hide_the_match(connected, fake_redis):
    _load(connected, fake_redis, ":1:greeting", "plain")
    connected.ui.searchInput.setText("plain")
    connected.keys.find_django_key("greeting")

    index = connected.ui.keyList.currentIndex()
    assert not connected.ui.keyList.isRowHidden(index.row(), index.parent())


def test_searches_every_page(connected, fake_redis, monkeypatch):
    monkeypatch.setattr(django_key, "FIND_PAGE_SIZE", 10)
    _load(connected, fake_redis, *(f":1:k{i}" for i in range(300)))
    for i in (0, 150, 299):
        connected.keys.find_django_key(f"k{i}")
        assert connected.content.shown_key["key"] == f":1:k{i}".encode()


def test_switching_db_stops_the_search(connected, fake_redis, monkeypatch, qtbot):
    _load(connected, fake_redis, ":1:greeting")
    release = threading.Event()
    calls = []

    def find(*args):
        calls.append(args)
        release.wait(5)
        return find_django_keys(*args)

    monkeypatch.setattr(key_panel, "find_django_keys", find)
    tasks = connected.workspace.tasks = TaskRunner(connected)
    connected.keys.find_django_key("greeting")
    connected.ui.dbList.activated.emit(1)
    release.set()
    qtbot.waitUntil(tasks.is_idle, timeout=5000)

    assert len(calls) == 1
    assert connected.content.shown_key is None
    assert key_list(connected) == []


def test_disconnecting_stops_the_search(connected, monkeypatch, qtbot):
    release = threading.Event()
    monkeypatch.setattr(key_panel, "find_django_keys", lambda *args: release.wait(5) and (0, [b":1:greeting"]))
    tasks = connected.workspace.tasks = TaskRunner(connected)
    connected.keys.find_django_key("greeting")
    assert connected.statusBar().currentMessage() == "Looking for greeting…"
    connected.connections.toggle()
    release.set()
    qtbot.waitUntil(tasks.is_idle, timeout=5000)

    assert connected.statusBar().currentMessage() == ""
    assert key_list(connected) == []


def test_errors_are_reported(connected, monkeypatch, warnings):
    def fail(*args):
        raise ConnectionError("gone")

    monkeypatch.setattr(key_panel, "find_django_keys", fail)
    connected.keys.find_django_key("greeting")
    assert warnings == ["Redis error: gone"]


def test_does_nothing_without_a_connection(window, warnings):
    window.keys.find_django_key("greeting")
    window.ui.actionFindDjangoKey.trigger()  # would block on the dialog
    assert warnings == []


# --- the dialog -----------------------------------------------------------------------------


def test_the_menu_asks_for_the_name(connected, fake_redis, monkeypatch):
    _load(connected, fake_redis, ":1:greeting")

    def answer(dialog):
        dialog.ui.keyNameInput.setText("greeting")
        dialog.accept()

    monkeypatch.setattr(FindDjangoKeyDialog, "exec", answer)
    connected.ui.actionFindDjangoKey.trigger()
    assert connected.content.shown_key["key"] == b":1:greeting"


def test_the_dialog_requires_a_name(qtbot, warnings):
    submitted = []
    dialog = FindDjangoKeyDialog(on_submit=submitted.append)
    qtbot.addWidget(dialog)
    dialog.accept()

    assert warnings == ["Key name is required."]
    assert submitted == []
    assert dialog.result() != QDialog.DialogCode.Accepted
