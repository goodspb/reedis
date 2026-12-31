"""The number of keys next to each db in the list follows what happens to the keys."""

import threading

import pytest
import redis

from core.redis_handler import get_key_counts
from tests.conftest import FakeRedis, key_index
from window import connection_panel, feedback
from window.task_runner import TaskRunner


@pytest.fixture(autouse=True)
def warnings(monkeypatch) -> list[str]:
    shown = []
    monkeypatch.setattr(feedback, "warn", lambda _window, message: shown.append(message))
    monkeypatch.setattr(feedback, "confirm", lambda *_: True)
    return shown


def _shown(w, db: int = 0) -> str:
    return w.ui.dbList.itemText(db)


def test_counts_by_db(fake_redis, fake_server):
    fake_redis.mset({"a": 1, "b": 1})
    FakeRedis(server=fake_server, db=3).set("c", 1)
    assert get_key_counts(fake_redis) == {0: 2, 3: 1}


def test_refreshing_shows_keys_added_elsewhere(connected, fake_redis, fake_server):
    assert (_shown(connected), _shown(connected, 15)) == ("db0 (0)", "db15 (0)")
    fake_redis.set("a", 1)
    FakeRedis(server=fake_server, db=15).mset({"b": 1, "c": 1})

    connected.ui.refreshKeysButton.click()

    assert (_shown(connected), _shown(connected, 15)) == ("db0 (1)", "db15 (2)")


def test_emptied_dbs_go_back_to_zero(connected, fake_redis):
    fake_redis.set("a", 1)
    connected.keys.refresh()
    fake_redis.flushdb()
    connected.keys.refresh()
    assert _shown(connected) == "db0 (0)"


def test_switching_db_updates_and_keeps_the_selection(connected, fake_server):
    FakeRedis(server=fake_server, db=2).set("a", 1)
    connected.ui.dbList.setCurrentIndex(2)
    connected.ui.dbList.activated.emit(2)
    assert connected.ui.dbList.currentText() == "db2 (1)"
    assert connected.ui.dbList.currentData() == 2


def test_adding_and_deleting_keys_updates(connected, fake_redis):
    connected.keys.create_key("a", "string")
    connected.keys.create_key("b", "string")
    assert _shown(connected) == "db0 (2)"

    connected.ui.keyList.setCurrentIndex(key_index(connected, "a"))
    connected.keys.delete_selected()
    assert _shown(connected) == "db0 (1)"


def test_clearing_a_cache_updates(connected, fake_redis):
    fake_redis.mset({":1:a": 1, ":1:b": 1, "plain": 1})
    connected.keys.refresh()
    connected.keys.clear_django_cache("", 1)
    assert _shown(connected) == "db0 (1)"


def test_a_failure_keeps_the_old_counts_quietly(connected, fake_redis, monkeypatch, warnings):
    fake_redis.set("a", 1)
    connected.keys.refresh()

    def fail(_r):
        raise redis.ResponseError("NOPERM")

    monkeypatch.setattr(connection_panel, "get_key_counts", fail)
    connected.keys.refresh()
    assert _shown(connected) == "db0 (1)"
    assert warnings == []


def test_counts_arriving_after_disconnecting_are_dropped(connected, monkeypatch, qtbot):
    release = threading.Event()
    monkeypatch.setattr(connection_panel, "get_key_counts", lambda _r: release.wait(5) and {0: 99})
    tasks = connected.workspace.tasks = TaskRunner(connected)
    connected.keys.refresh()
    connected.connections.toggle()
    connected.ui.dbList.addItem("other server's")
    release.set()
    qtbot.waitUntil(tasks.is_idle, timeout=5000)
    assert _shown(connected) == "other server's"
