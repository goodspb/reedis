"""Switching connection or db closes the open key: a later write must never land on another server or db."""

import fakeredis
import pytest

from core import database_handler as dbh
from core import redis_handler
from core.key_writer import NewMember
from core.redis_handler import RedisSession
from tests.conftest import FakeRedis, key_list, make_connection, open_key, table_rows
from window import feedback
from window import main_window as mw
from window.task_runner import TaskRunner
from window.workspace import STACK_INFO

A, B = 0, 1  # rows of the connection list


@pytest.fixture(autouse=True)
def warnings(monkeypatch) -> list[str]:
    """Warnings are recorded: a real box would block the test."""
    shown = []
    monkeypatch.setattr(feedback, "warn", lambda _window, message: shown.append(message))
    return shown


@pytest.fixture
def servers():
    return {"a": fakeredis.FakeServer(), "b": fakeredis.FakeServer()}


@pytest.fixture
def redis_a(servers):
    return FakeRedis(server=servers["a"])


@pytest.fixture
def redis_b(servers):
    return FakeRedis(server=servers["b"])


@pytest.fixture
def two_servers(qtbot, db, servers, monkeypatch):
    """A window connected to "a"; "b" is saved but not connected. Each has a server of its own."""

    def fake_open(connection):
        def client(n):
            return FakeRedis(server=servers[connection.name], db=n)

        return RedisSession(client=client(0), client_factory=client)

    monkeypatch.setattr(redis_handler, "open_redis_session", fake_open)
    for name in servers:
        dbh.add_or_edit_connections(make_connection(name=name), create=True)
    w = mw.MainWindow(tasks=TaskRunner(inline=True))
    qtbot.addWidget(w)
    w.ui.connectButton.click()
    return w


def _select(w, row: int) -> None:
    w.ui.connectionList.setCurrentIndex(row)
    w.ui.connectionList.activated.emit(row)


def _connect_to_b(w) -> None:
    _select(w, B)
    w.ui.connectButton.click()


def _switch_to_db1(w) -> None:
    w.ui.dbList.setCurrentIndex(1)
    w.ui.dbList.activated.emit(1)


def _disconnect(w) -> None:
    w.ui.connectButton.click()


def _select_unconnected(w) -> None:
    _select(w, B)


LEAVING = [_connect_to_b, _switch_to_db1, _disconnect, _select_unconnected]


def _try_every_write(w) -> None:
    """What the user (or a dialog left open) could still trigger with no key opened since the switch."""
    w.ui.saveContentButton.click()
    w.content.add_member(NewMember("added"))
    w.content.delete_current_row()


def _all_data(*clients) -> list[dict]:
    return [{key: r.dump(key) for key in r.keys()} for r in clients]


@pytest.mark.parametrize("leave", LEAVING)
def test_leaving_closes_the_open_string(two_servers, redis_a, leave):
    redis_a.set("k", "from-a", ex=100)
    two_servers.keys.search()
    open_key(two_servers, "k")

    leave(two_servers)

    ui = two_servers.ui
    assert two_servers.content.shown_key is None
    assert ui.contentStrEdit.toPlainText() == ""
    assert (ui.typeShowInput.text(), ui.ttlShowEditInput.text()) == ("", "")
    assert ui.stackedContents.currentIndex() == STACK_INFO


@pytest.mark.parametrize("leave", LEAVING)
def test_leaving_closes_the_open_table(two_servers, redis_a, leave):
    redis_a.rpush("k", "x")
    two_servers.keys.search()
    open_key(two_servers, "k")

    leave(two_servers)

    assert two_servers.content.shown_key is None
    assert table_rows(two_servers) == []


@pytest.mark.parametrize("leave", LEAVING)
@pytest.mark.parametrize("key_type", ["string", "list"])
def test_no_write_reaches_any_server_after_leaving(two_servers, servers, redis_a, redis_b, leave, key_type):
    clients = (redis_a, FakeRedis(server=servers["a"], db=1), redis_b)
    for i, r in enumerate(clients):
        r.set("k", f"value {i}") if key_type == "string" else r.rpush("k", f"value {i}")
    before = _all_data(*clients)
    two_servers.keys.search()
    open_key(two_servers, "k")

    leave(two_servers)
    _try_every_write(two_servers)

    assert _all_data(*clients) == before


def test_keys_can_not_be_added_while_an_unconnected_entry_is_selected(two_servers, redis_a, redis_b):
    _select(two_servers, B)
    two_servers.keys.create_key("new", "string")
    assert (redis_a.keys(), redis_b.keys()) == ([], [])


def test_going_back_to_an_open_connection_shows_it_again(two_servers, redis_a, redis_b):
    redis_a.set("in-a", 1)
    redis_b.set("in-b", 1)
    _connect_to_b(two_servers)
    assert key_list(two_servers) == ["in-b"]

    _select(two_servers, A)

    assert key_list(two_servers) == ["in-a"]
    two_servers.keys.create_key("new", "string")
    assert (redis_a.exists("new"), redis_b.exists("new")) == (1, 0)


def test_saving_a_key_opened_after_the_switch_works(two_servers, redis_a, redis_b):
    redis_a.set("k", "from-a")
    redis_b.set("k", "from-b")
    two_servers.keys.search()
    open_key(two_servers, "k")
    _connect_to_b(two_servers)
    open_key(two_servers, "k")

    two_servers.ui.contentStrEdit.setPlainText("edited")
    two_servers.ui.saveContentButton.click()

    assert (redis_a.get("k"), redis_b.get("k")) == (b"from-a", b"edited")
