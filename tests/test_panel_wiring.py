"""The window's buttons and signals reach the panels with the right arguments.

clicked(bool) and activated(int) pass an argument; a slot with a matching parameter would receive it
(e.g. a refresh landing in ``from_start=False``), so these drive the real widgets.
"""

from tests.conftest import FakeRedis, key_list, open_key, table_rows
from window import content_panel, key_panel


def test_refresh_keys_button_restarts_the_list(connected, fake_redis):
    fake_redis.mset({f"k{i}": i for i in range(150)})
    connected.keys.search()
    connected.ui.loadMoreKeyButton.click()
    assert len(key_list(connected)) == 150

    fake_redis.delete(*[f"k{i}" for i in range(100)])
    connected.ui.refreshKeysButton.click()

    assert len(key_list(connected)) == 50


def test_search_box_filters_keys(connected, fake_redis):
    fake_redis.mset({"user:1": 1, "order:1": 1})
    connected.ui.searchInput.setText("user")
    connected.ui.searchInput.returnPressed.emit()
    assert key_list(connected) == ["user:1"]


def test_clicking_a_key_shows_its_content(connected, fake_redis):
    fake_redis.rpush("l", "a")
    connected.keys.search()
    connected.ui.keyList.clicked.emit(connected.ui.keyList.model().index(0, 0))
    assert table_rows(connected) == [["a"]]


def test_refresh_content_button_reloads_from_start(connected, fake_redis):
    fake_redis.rpush("l", *range(150))
    connected.keys.search()
    open_key(connected, "l")
    connected.ui.loadMoreContentButton.click()
    assert len(table_rows(connected)) == 150

    connected.ui.refreshContentButton.click()

    assert len(table_rows(connected)) == 100


def test_db_list_activation_switches_db(connected, fake_server):
    FakeRedis(server=fake_server, db=2).set("in2", 1)
    connected.ui.dbList.activated.emit(2)
    assert key_list(connected) == ["in2"]


def test_disconnect_clears_keys_and_content(connected, fake_redis):
    fake_redis.rpush("l", "a")
    connected.keys.search()
    open_key(connected, "l")

    connected.ui.connectButton.click()

    assert key_list(connected) == []
    assert table_rows(connected) == []


def test_add_key_button_creates_key_through_dialog(connected, fake_redis, monkeypatch):
    def fill_and_ok(dialog):
        dialog.ui.keyNameInput.setText("new")
        dialog.ui.keyTypeList.setCurrentText("set")
        dialog.accept()

    monkeypatch.setattr(key_panel.AddKeyDialog, "exec", fill_and_ok)
    connected.ui.addKeyButton.click()

    assert fake_redis.type("new") == b"set"
    assert key_list(connected) == ["new"]


def test_add_member_button_adds_through_dialog(connected, fake_redis, monkeypatch):
    fake_redis.sadd("s", "a")
    connected.keys.search()
    open_key(connected, "s")

    def fill_and_ok(dialog):
        dialog.ui.ValueTextEdit.setPlainText("b")
        dialog.accept()

    monkeypatch.setattr(content_panel.AddMemberDialog, "exec", fill_and_ok)
    connected.ui.addMemberButton.click()

    assert fake_redis.smembers("s") == {b"a", b"b"}
    assert sorted(table_rows(connected)) == [["a"], ["b"]]
