import pytest

from core.key_writer import NewMember, add_member, create_key, parse_stream_fields


@pytest.mark.parametrize("key_type", ["string", "list", "hash", "set", "zset", "stream"])
def test_create_key_of_each_type(fake_redis, key_type):
    create_key(fake_redis, "new", key_type)
    assert fake_redis.type("new") == key_type.encode()


def test_create_key_rejects_unknown_type(fake_redis):
    with pytest.raises(ValueError, match="ReJSON-RL"):
        create_key(fake_redis, "new", "ReJSON-RL")


def test_add_member_list_appends(fake_redis):
    fake_redis.rpush("l", "a")
    add_member(fake_redis, "l", "list", NewMember(value="b"))
    assert fake_redis.lrange("l", 0, -1) == [b"a", b"b"]


def test_add_member_hash(fake_redis):
    add_member(fake_redis, "h", "hash", NewMember(value="v", field="f"))
    assert fake_redis.hget("h", "f") == b"v"


def test_add_member_set(fake_redis):
    add_member(fake_redis, "s", "set", NewMember(value="m"))
    assert fake_redis.smembers("s") == {b"m"}


def test_add_member_zset(fake_redis):
    add_member(fake_redis, "z", "zset", NewMember(value="m", score="2.5"))
    assert fake_redis.zscore("z", "m") == 2.5


def test_add_member_stream(fake_redis):
    add_member(fake_redis, "x", "stream", NewMember(value='{"a": "1"}', stream_id="*"))
    ((_, fields),) = fake_redis.xrange("x")
    assert fields == {b"a": b"1"}


def test_add_member_rejects_unknown_type(fake_redis):
    with pytest.raises(ValueError, match="string"):
        add_member(fake_redis, "k", "string", NewMember(value="v"))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": "1", "n": 2}', {"a": "1", "n": "2"}),
        ('["x", "y"]', {"0": "x", "1": "y"}),
    ],
)
def test_parse_stream_fields(text, expected):
    assert parse_stream_fields(text) == expected


@pytest.mark.parametrize("text", ["not json", "42", '"s"', "{}", "[]"])
def test_parse_stream_fields_rejects_non_objects(text):
    with pytest.raises(ValueError):
        parse_stream_fields(text)
