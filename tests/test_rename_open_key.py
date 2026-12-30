"""Renaming the open key: the content panel follows it, so nothing is written under the old name."""

import threading

import pytest
from PySide6.QtWidgets import QMessageBox

from core import content_loader
from core.key_writer import rename_key
from tests.conftest import FakeRedis, key_index, key_list, open_key, table_rows
from window import content_panel, key_panel
from window.task_runner import TaskRunner


@pytest.fixture(autouse=True)
def warnings(monkeypatch) -> list[str]:
    """What the user was warned about; a real message box would block the test."""
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: shown.append(args[2]))
    return shown


def _load(w, r, **values) -> None:
    r.mset(values)
    w.keys.refresh()


def _rename(w, old: str, new: str) -> None:
    index = key_index(w, old)
    w.keys.begin_rename(index)
    w.ui.keyList.model().setData(index, new)


@pytest.fixture
def slow_rename(connected, monkeypatch, qtbot):
    """Rename "old" to "new" in the background, doing ``meanwhile`` before Redis gets the rename."""

    def run(meanwhile):
        release = threading.Event()
        monkeypatch.setattr(key_panel, "rename_key", lambda *args: release.wait(5) and rename_key(*args))
        workspace = connected.workspace
        inline, background = workspace.tasks, TaskRunner(connected)
        workspace.tasks = background
        _rename(connected, "old", "new")
        workspace.tasks = inline
        meanwhile()
        release.set()
        qtbot.waitUntil(background.is_idle, timeout=5000)

    return run


def test_saving_after_a_rename_writes_to_the_new_name(connected, fake_redis):
    _load(connected, fake_redis, old="v")
    open_key(connected, "old")
    connected.ui.contentStrEdit.setPlainText("being edited")

    _rename(connected, "old", "new")
    assert connected.ui.contentStrEdit.toPlainText() == "being edited"
    connected.ui.ttlShowEditInput.setText("100")
    connected.ui.saveContentButton.click()

    assert fake_redis.keys() == [b"new"]
    assert fake_redis.get("new") == b"being edited"
    assert 0 < fake_redis.ttl("new") <= 100


def test_saving_only_the_ttl_after_a_rename(connected, fake_redis):
    _load(connected, fake_redis, old="v")
    open_key(connected, "old")
    _rename(connected, "old", "new")
    connected.ui.ttlShowEditInput.setText("100")
    connected.ui.saveContentButton.click()

    assert 0 < fake_redis.ttl("new") <= 100


def test_table_edits_after_a_rename_use_the_new_name(connected, fake_redis):
    fake_redis.rpush("old", "a", "b")
    connected.keys.refresh()
    open_key(connected, "old")
    _rename(connected, "old", ":1:new")
    connected.ui.contentTable.setCurrentIndex(connected.ui.contentTable.model().index(0, 0))
    connected.content.delete_current_row()

    assert fake_redis.keys() == [b":1:new"]
    assert table_rows(connected) == [["b"]]


def test_the_django_name_follows(connected, fake_redis):
    _load(connected, fake_redis, **{":1:old": "v"})
    open_key(connected, ":1:old")
    _rename(connected, ":1:old", ":1:new")
    assert connected.ui.djangoKeyEdit.text() == "new"

    _rename(connected, ":1:new", "plain")
    assert connected.ui.djangoKeyEdit.isHidden()


def test_renaming_another_key_leaves_the_open_one(connected, fake_redis):
    _load(connected, fake_redis, a="1", b="2")
    open_key(connected, "a")
    _rename(connected, "b", "c")
    assert connected.content.shown_key["key"] == b"a"


def test_a_refused_rename_leaves_the_open_key(connected, fake_redis, warnings):
    _load(connected, fake_redis, a="1", b="2")
    open_key(connected, "a")
    _rename(connected, "a", "b")
    assert "already exists" in warnings[0]
    assert connected.content.shown_key["key"] == b"a"


def test_follows_even_if_the_list_was_reloaded_meanwhile(connected, fake_redis, slow_rename):
    _load(connected, fake_redis, old="v")
    open_key(connected, "old")
    slow_rename(connected.keys.refresh)

    assert connected.content.shown_key["key"] == b"new"


def test_a_rename_finishing_after_a_db_switch_touches_nothing(connected, fake_redis, fake_server, slow_rename):
    FakeRedis(server=fake_server, db=1).set("old", "other db")
    _load(connected, fake_redis, old="v")

    def switch_db():
        connected.ui.dbList.activated.emit(1)
        open_key(connected, "old")

    slow_rename(switch_db)

    assert fake_redis.keys() == [b"new"]
    assert connected.content.shown_key["key"] == b"old"
    assert key_list(connected) == ["old"]


def test_content_still_loading_is_loaded_under_the_new_name(connected, fake_redis, monkeypatch, qtbot, warnings):
    _load(connected, fake_redis, old="v")
    renamed = threading.Event()

    def load(r, key, **kwargs):
        if key == b"old":
            renamed.wait(5)
        return content_loader.load_content(r, key, **kwargs)

    monkeypatch.setattr(content_panel, "load_content", load)
    tasks = connected.workspace.tasks = TaskRunner(connected)
    open_key(connected, "old")
    _rename(connected, "old", "new")
    qtbot.waitUntil(lambda: connected.content.shown_key is not None, timeout=5000)
    renamed.set()
    qtbot.waitUntil(tasks.is_idle, timeout=5000)

    assert connected.content.shown_key["key"] == b"new"
    assert connected.ui.contentStrEdit.toPlainText() == "v"
    assert warnings == []
