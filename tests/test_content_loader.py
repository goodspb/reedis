import pytest

from core.content_loader import KeyNotFoundError, load_content
from core.redis_data_handler.redis_data_handler import Page, StringValue
from core.redis_data_handler.redis_data_handler_factory import UnsupportedTypeError


def test_loads_string_with_type_and_ttl(fake_redis):
    fake_redis.set("s", "hello", ex=100)

    loaded = load_content(fake_redis, b"s", view="Raw")

    assert loaded.key == b"s"
    assert loaded.key_type == "string"
    assert 0 < loaded.ttl <= 100
    assert loaded.value == StringValue("hello", editable=True, size=5)


def test_loads_first_table_page(fake_redis):
    fake_redis.hset("h", "f", "v")

    loaded = load_content(fake_redis, b"h", view="Raw")

    assert loaded.key_type == "hash"
    assert loaded.ttl == -1
    assert isinstance(loaded.value, Page)
    assert [tuple(c.value for c in row) for row in loaded.value.rows] == [(b"f", b"v")]


def test_next_page_uses_known_type_and_cursor(fake_redis):
    fake_redis.rpush("l", *[str(i) for i in range(5)])

    loaded = load_content(fake_redis, b"l", view="Raw", key_type="list", cursor=3, count=10)

    assert [row[0].value for row in loaded.value.rows] == [b"3", b"4"]
    assert loaded.value.next_cursor is None


def test_match_and_range_are_passed_through(fake_redis):
    fake_redis.hset("h", mapping={"user:1": "a", "other": "b"})
    loaded = load_content(fake_redis, b"h", view="Raw", match="user:*")
    assert [row[0].value for row in loaded.value.rows] == [b"user:1"]


def test_missing_key_raises(fake_redis):
    with pytest.raises(KeyNotFoundError, match="gone"):
        load_content(fake_redis, b"gone", view="Raw")


def test_unsupported_type_raises(fake_redis, monkeypatch):
    monkeypatch.setattr(fake_redis, "type", lambda key: b"ReJSON-RL")
    with pytest.raises(UnsupportedTypeError):
        load_content(fake_redis, b"doc", view="Raw")
