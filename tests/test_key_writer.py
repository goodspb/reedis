import pytest
from redis.exceptions import RedisClusterException, ResponseError

from core.key_writer import CrossSlotError, NewMember, add_member, create_key, parse_stream_fields, rename_key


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


# --- rename_key -------------------------------------------------------------------------------


class _Refusing:
    """A client whose RENAMENX fails the way Redis Cluster (or something else) does."""

    def __init__(self, error):
        self.error = error

    def renamenx(self, old, new):
        raise self.error


def test_rename_key_renames(fake_redis):
    fake_redis.set("a", "1")

    assert rename_key(fake_redis, b"a", b"b") is True
    assert fake_redis.get("b") == b"1"


def test_rename_key_refuses_existing_name(fake_redis):
    fake_redis.set("a", "1")
    fake_redis.set("b", "2")

    assert rename_key(fake_redis, b"a", b"b") is False
    assert fake_redis.get("b") == b"2"


@pytest.mark.parametrize(
    "error",
    [
        RedisClusterException("RENAMENX - all keys must map to the same key slot"),  # redis-py refuses first
        ResponseError("CROSSSLOT Keys in request don't hash to the same slot"),  # or the server does
    ],
    ids=["client-side", "server-side"],
)
def test_rename_key_across_cluster_slots_explains_hash_tags(error):
    with pytest.raises(CrossSlotError) as raised:
        rename_key(_Refusing(error), b"user:1", b"user:2")

    message = str(raised.value)
    assert "'user:1'" in message and "'user:2'" in message
    assert "hash tag" in message and "{" in message
    assert "CROSSSLOT" not in message and "RENAMENX" not in message


@pytest.mark.parametrize(
    "error",
    [RedisClusterException("cluster is down"), ResponseError("WRONGTYPE")],
    ids=["other-cluster-error", "other-response-error"],
)
def test_rename_key_lets_other_errors_through(error):
    with pytest.raises(type(error)):
        rename_key(_Refusing(error), b"a", b"b")
