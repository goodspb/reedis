"""Pure data-layer tests for the per-type handlers: no Qt, no window."""

import pickle
import subprocess
import sys

import pytest

from core.redis_data_handler.redis_data_handler import (
    Cell,
    ContentKind,
    NameTakenError,
    Page,
    StringValue,
)
from core.redis_data_handler.redis_data_handler_factory import UnsupportedTypeError, get_handler

BIN = b"\xff\xfe"


def load_all(handler, r, key, count=100, **kw) -> list[tuple]:
    rows, cursor = [], 0
    while cursor is not None:
        page = handler.load_page(r, key, cursor, count=count, **kw)
        rows.extend(page.rows)
        cursor = page.next_cursor
    return rows


def values(rows) -> list[tuple]:
    return [tuple(cell.value for cell in row) for row in rows]


# --- isolation --------------------------------------------------------------------------------


def test_handlers_do_not_import_qt():
    code = (
        "import sys, core.redis_data_handler.redis_data_handler_factory as f; "
        "sys.exit(1 if any(m.startswith('PySide6') for m in sys.modules) else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_factory_maps_types_and_rejects_unknown():
    assert {t: get_handler(t).kind for t in ("string", "list")} == {
        "string": ContentKind.STRING,
        "list": ContentKind.TABLE,
    }
    with pytest.raises(UnsupportedTypeError, match="ReJSON-RL"):
        get_handler("ReJSON-RL")


def test_cell_raw_marks_binary_read_only():
    assert Cell.raw(b"text") == Cell(b"text", editable=True)
    assert Cell.raw(BIN) == Cell(BIN, editable=False)
    assert Cell.raw(b"text", editable=False).editable is False


# --- string -----------------------------------------------------------------------------------


def test_string_load_views(fake_redis):
    handler = get_handler("string")
    fake_redis.set("s", '{"a":1}')
    fake_redis.set("b", BIN)
    fake_redis.set("d", pickle.dumps([1, 2]))

    assert handler.load(fake_redis, "s", "Raw") == StringValue('{"a":1}', editable=True, size=7)
    assert handler.load(fake_redis, "s", "JSON").text == '{\n    "a": 1\n}'
    assert handler.load(fake_redis, "b", "Raw") == StringValue("\\xff\\xfe", editable=False, size=2)
    pickled_size = len(pickle.dumps([1, 2]))
    assert handler.load(fake_redis, "d", "Pickle") == StringValue(
        "[1, 2]", editable=False, size=pickled_size, encoding="pickle"
    )


def test_string_load_missing_key(fake_redis):
    assert get_handler("string").load(fake_redis, "nope", "Raw") == StringValue("", editable=True, size=0)


@pytest.mark.parametrize(("ttl", "expect_ttl"), [(-1, -1), (100, 100)])
def test_string_save_sets_value_and_ttl(fake_redis, ttl, expect_ttl):
    fake_redis.set("s", "old", ex=500)
    get_handler("string").save(fake_redis, "s", "new", ttl)
    assert fake_redis.get("s") == b"new"
    assert fake_redis.ttl("s") == expect_ttl


# --- list -------------------------------------------------------------------------------------


def test_list_pages_by_offset(fake_redis):
    fake_redis.rpush("l", *[str(i) for i in range(5)])
    handler = get_handler("list")

    first = handler.load_page(fake_redis, "l", 0, count=2)
    assert first == Page(headers=("Value",), rows=((Cell.raw(b"0"),), (Cell.raw(b"1"),)), next_cursor=2)
    assert values(load_all(handler, fake_redis, "l", count=2)) == [(str(i).encode(),) for i in range(5)]


def test_list_delete_and_edit(fake_redis):
    fake_redis.rpush("l", "a", "b", "a")
    handler = get_handler("list")

    handler.delete_row(fake_redis, "l", 2, (b"a",))
    assert handler.edit_cell(fake_redis, "l", 1, 0, "B", (b"b",)) == b"B"

    assert fake_redis.lrange("l", 0, -1) == [b"a", b"B"]


# --- hash -------------------------------------------------------------------------------------


def test_hash_load_filter_edit_delete(fake_redis):
    fake_redis.hset("h", mapping={"user:1": "a", "user:2": BIN, "other": "c"})
    handler = get_handler("hash")
    assert handler.supports_match

    rows = load_all(handler, fake_redis, "h", match="user:*")
    assert sorted(values(rows)) == [(b"user:1", b"a"), (b"user:2", BIN)]
    assert {r[0].value: r[1].editable for r in rows} == {b"user:1": True, b"user:2": False}

    assert handler.edit_cell(fake_redis, "h", 0, 1, "A", (b"user:1", b"a")) == b"A"
    assert handler.edit_cell(fake_redis, "h", 0, 0, "u1", (b"user:1", b"A")) == b"u1"
    handler.delete_row(fake_redis, "h", 0, (b"other", b"c"))

    assert fake_redis.hgetall("h") == {b"u1": b"A", b"user:2": BIN}


def test_hash_rename_onto_existing_field_raises(fake_redis):
    fake_redis.hset("h", mapping={"a": "1", "b": "2"})
    with pytest.raises(NameTakenError):
        get_handler("hash").edit_cell(fake_redis, "h", 0, 0, "b", (b"a", b"1"))
    assert fake_redis.hgetall("h") == {b"a": b"1", b"b": b"2"}


# --- set / zset -------------------------------------------------------------------------------


def test_set_load_edit_delete(fake_redis):
    fake_redis.sadd("s", "m1", "m2")
    handler = get_handler("set")

    assert sorted(values(load_all(handler, fake_redis, "s"))) == [(b"m1",), (b"m2",)]
    with pytest.raises(NameTakenError):
        handler.edit_cell(fake_redis, "s", 0, 0, "m2", (b"m1",))
    assert handler.edit_cell(fake_redis, "s", 0, 0, "m3", (b"m1",)) == b"m3"
    handler.delete_row(fake_redis, "s", 0, (b"m2",))

    assert fake_redis.smembers("s") == {b"m3"}


def test_zset_load_edit_delete(fake_redis):
    fake_redis.zadd("z", {"m": 1.5, BIN: 2})
    handler = get_handler("zset")

    page = handler.load_page(fake_redis, "z", 0, count=100)
    assert page.headers == ("Member", "Score")
    assert sorted(values(page.rows)) == [(b"m", 1.5), (BIN, 2.0)]

    assert handler.edit_cell(fake_redis, "z", 0, 1, "3", (b"m", 1.5)) == 3.0
    assert handler.edit_cell(fake_redis, "z", 0, 0, "n", (b"m", 3.0)) == b"n"
    handler.delete_row(fake_redis, "z", 1, (BIN, 2.0))

    assert fake_redis.zrange("z", 0, -1, withscores=True) == [(b"n", 3.0)]


# --- stream -----------------------------------------------------------------------------------


def test_stream_range_and_delete(fake_redis):
    first = fake_redis.xadd("x", {"k": "v"})
    fake_redis.xadd("x", {"k": BIN})
    handler = get_handler("stream")
    assert handler.supports_range and not handler.supports_match

    page = handler.load_page(fake_redis, "x", 0, count=100, value_range=("", ""))  # empty = whole stream
    assert page.next_cursor is None
    assert [row[1].value for row in page.rows] == ['{"k": "v"}', '{"k": "\\\\xff\\\\xfe"}']
    assert not any(cell.editable for row in page.rows for cell in row)

    only_first = handler.load_page(fake_redis, "x", 0, count=100, value_range=("-", first))
    assert len(only_first.rows) == 1

    handler.delete_row(fake_redis, "x", 0, (first, '{"k": "v"}'))
    assert fake_redis.xlen("x") == 1


def test_stream_cells_refuse_edits(fake_redis):
    with pytest.raises(NotImplementedError, match="read-only"):
        get_handler("stream").edit_cell(fake_redis, "x", 0, 1, "v", (b"0-1", "{}"))
