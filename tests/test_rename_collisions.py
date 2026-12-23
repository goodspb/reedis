"""Renaming onto a name that already exists must refuse instead of overwriting data."""

import pytest

from tests.conftest import key_list, open_key, table_rows
from window import main_window as mw


@pytest.fixture
def warnings(monkeypatch):
    calls = []
    monkeypatch.setattr(mw.QMessageBox, "warning", lambda *a, **k: calls.append(a[2]))
    return calls


def _edit_cell(w, row, column, text):
    model = w.ui.contentTable.model()
    index = model.index(row, column)
    w.table_content_double_clicked(index)
    model.setData(index, text)


def _row_of(w, text):
    return [r[0] for r in table_rows(w)].index(text)


def test_key_rename_onto_existing_key_refuses(connected, fake_redis, warnings):
    fake_redis.set("a", "A")
    fake_redis.set("b", "B")
    connected._search_input_key()
    model = connected.ui.keyList.model()
    index = model.index(key_list(connected).index("a"), 0)

    connected.key_double_clicked(index)
    model.setData(index, "b")

    assert (fake_redis.get("a"), fake_redis.get("b")) == (b"A", b"B")
    assert warnings and "b" in warnings[0]
    assert sorted(key_list(connected)) == ["a", "b"]  # display restored


def test_key_rename_still_works_after_refusal(connected, fake_redis, warnings):
    fake_redis.set("a", "A")
    fake_redis.set("b", "B")
    connected._search_input_key()
    model = connected.ui.keyList.model()
    index = model.index(key_list(connected).index("a"), 0)
    connected.key_double_clicked(index)
    model.setData(index, "b")

    connected.key_double_clicked(index)
    model.setData(index, "c")

    assert fake_redis.get("c") == b"A"


def test_hash_field_rename_onto_existing_field_refuses(connected, fake_redis, warnings):
    fake_redis.hset("h", mapping={"f1": "v1", "f2": "v2"})
    connected._search_input_key()
    open_key(connected, "h")
    row = _row_of(connected, "f1")

    _edit_cell(connected, row, 0, "f2")

    assert fake_redis.hgetall("h") == {b"f1": b"v1", b"f2": b"v2"}
    assert warnings
    assert table_rows(connected)[row][0] == "f1"


def test_zset_member_rename_onto_existing_member_refuses(connected, fake_redis, warnings):
    fake_redis.zadd("z", {"m1": 1, "m2": 2})
    connected._search_input_key()
    open_key(connected, "z")
    row = _row_of(connected, "m1")

    _edit_cell(connected, row, 0, "m2")

    assert fake_redis.zrange("z", 0, -1, withscores=True) == [(b"m1", 1.0), (b"m2", 2.0)]
    assert warnings
    assert table_rows(connected)[row][0] == "m1"


def test_set_member_rename_onto_existing_member_refuses(connected, fake_redis, warnings):
    fake_redis.sadd("s", "m1", "m2")
    connected._search_input_key()
    open_key(connected, "s")
    row = _row_of(connected, "m1")

    _edit_cell(connected, row, 0, "m2")

    assert fake_redis.smembers("s") == {b"m1", b"m2"}
    assert warnings
    assert table_rows(connected)[row][0] == "m1"


def test_refused_cell_can_be_renamed_again(connected, fake_redis, warnings):
    fake_redis.hset("h", mapping={"f1": "v1", "f2": "v2"})
    connected._search_input_key()
    open_key(connected, "h")
    row = _row_of(connected, "f1")
    _edit_cell(connected, row, 0, "f2")

    _edit_cell(connected, row, 0, "f3")

    assert fake_redis.hgetall("h") == {b"f3": b"v1", b"f2": b"v2"}
