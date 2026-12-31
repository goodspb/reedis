"""Everything Reedis does, against real TLS, mutual-TLS, Sentinel and Cluster deployments."""

import uuid

import pytest
from redis.cluster import RedisCluster
from redis.crc import key_slot

from core.codec import to_display
from core.content_loader import load_content
from core.django_key import find_cache_keys, find_django_keys
from core.key_writer import CrossSlotError, create_key, delete_keys, rename_key
from core.read_only import ReadOnlyError
from core.redis_data_handler.redis_data_handler import Page, StringValue
from core.redis_data_handler.redis_data_handler_factory import get_handler
from core.redis_handler import (
    ConnectError,
    check_connection,
    connect_and_describe,
    get_key_counts,
    get_keys,
    open_redis_session,
)
from tests.integration.conftest import connection

KEY_COUNT = 250  # more than one SCAN page, spread over every cluster node


@pytest.fixture
def session(deployment):
    kind, conn = deployment
    opened = open_redis_session(conn)
    yield kind, opened
    opened.close()


@pytest.fixture
def prefix(session):
    """A key prefix of this test's own; its keys are removed afterwards."""
    _, opened = session
    value = f"it:{uuid.uuid4().hex[:8]}:"
    yield value
    keys = list(opened.client.scan_iter(match=f"{value}*"))
    for key in keys:  # one by one: a cluster cannot DEL keys of different slots at once
        opened.client.delete(key)


def _shown(value) -> str:
    return to_display(value) if isinstance(value, bytes) else str(value)


def _all_keys(r, match: str) -> list[bytes]:
    cursor, keys = 0, []
    while True:
        cursor, page = get_keys(r, cursor, match, 100)
        keys += page
        if cursor == 0:
            return keys


def test_finding_a_django_key(session):
    """Real SCAN patterns: special characters in the name, and every cluster node."""
    _, opened = session
    r = opened.client
    django_prefix = f"it{uuid.uuid4().hex}"
    name = "user:[1]*?\\"
    keys = [f"{django_prefix}:{version}:{name}".encode() for version in range(1, 21)]
    others = [f"{django_prefix}:1:user:1xx".encode(), f"{django_prefix}:1:{name}x".encode()]
    try:
        for key in keys + others:
            r.set(key, "v")
        cursor, found = find_django_keys(r, name.encode())
        while cursor != 0:
            cursor, page = find_django_keys(r, name.encode(), cursor)
            found += page
        assert set(found) == set(keys)
    finally:
        for key in keys + others:
            r.delete(key)


def test_clearing_a_django_cache(session):
    """Real SCAN patterns and deletes, on every cluster node."""
    _, opened = session
    r = opened.client
    prefix = f"it[{uuid.uuid4().hex}]*"
    wanted = [f"{prefix}:2:k{i}".encode() for i in range(20)]
    others = [f"{prefix}:1:k".encode(), f"x{prefix}:2:k".encode(), f"{prefix}x:2:k".encode()]
    try:
        for key in wanted + others:
            r.set(key, "v")
        cursor, found = find_cache_keys(r, prefix.encode(), 2)
        while cursor != 0:
            cursor, page = find_cache_keys(r, prefix.encode(), 2, cursor)
            found += page
        assert set(found) == set(wanted)
        assert delete_keys(r, list(set(found))) == len(wanted)
        assert all(r.exists(key) for key in others)
    finally:
        for key in wanted + others:
            r.delete(key)


def test_key_counts_include_every_node(session):
    _, opened = session
    r = opened.client
    keys = [f"it:{uuid.uuid4().hex}" for _ in range(20)]  # spread over a cluster's nodes
    before = get_key_counts(r).get(0, 0)
    try:
        for key in keys:
            r.set(key, "v")
        assert get_key_counts(r)[0] == before + len(keys)
    finally:
        for key in keys:
            r.delete(key)


def test_connect_and_describe(deployment):
    kind, conn = deployment
    server = connect_and_describe(conn)
    try:
        assert server.info["redis_version"]
        assert server.db_count == (1 if kind == "cluster" else 16)
    finally:
        server.session.close()


def test_check_connection(deployment):
    """What the dialog's "Test connection" button runs."""
    kind, conn = deployment
    summary = check_connection(conn)
    assert summary.startswith("Connected: Redis ")
    assert summary.endswith("1 database" if kind == "cluster" else "16 databases")


def test_listing_keys_pages_through_every_key(session, prefix):
    _, opened = session
    r = opened.client
    for i in range(KEY_COUNT):
        r.set(f"{prefix}{i}", i)

    keys = _all_keys(r, f"{prefix}*")

    assert sorted(keys) == sorted(f"{prefix}{i}".encode() for i in range(KEY_COUNT))


@pytest.mark.parametrize(
    ("key_type", "setup", "expected"),
    [
        ("string", lambda r, k: r.set(k, "hello"), "hello"),
        ("list", lambda r, k: r.rpush(k, "a", "b"), [["a"], ["b"]]),
        ("hash", lambda r, k: r.hset(k, mapping={"f": "v"}), [["f", "v"]]),
        ("set", lambda r, k: r.sadd(k, "m"), [["m"]]),
        ("zset", lambda r, k: r.zadd(k, {"m": 2}), [["m", "2.0"]]),  # score shown as float
    ],
)
def test_loading_each_type(session, prefix, key_type, setup, expected):
    _, opened = session
    key = f"{prefix}{key_type}".encode()
    setup(opened.client, key)

    loaded = load_content(opened.client, key, view="Raw")

    assert loaded.key_type == key_type
    if isinstance(loaded.value, StringValue):
        assert loaded.value.text == expected
    else:
        assert isinstance(loaded.value, Page)
        assert [[_shown(cell.value) for cell in row] for row in loaded.value.rows] == expected


def test_stream_loads(session, prefix):
    _, opened = session
    key = f"{prefix}stream".encode()
    opened.client.xadd(key, {"f": "v"})
    loaded = load_content(opened.client, key, view="Raw")
    assert loaded.key_type == "stream"
    assert len(loaded.value.rows) == 1


def test_edits_reach_the_server(session, prefix):
    _, opened = session
    r = opened.client
    string_key, hash_key, list_key = (f"{prefix}{n}".encode() for n in ("s", "h", "l"))
    r.set(string_key, "old")
    r.hset(hash_key, mapping={"a": "1"})
    r.rpush(list_key, "x", "y")

    get_handler("string").save(r, string_key, "new", 100)
    get_handler("hash").edit_cell(r, hash_key, 0, 0, "b", [b"a", b"1"])
    get_handler("list").delete_row(r, list_key, 0, (b"x",))

    assert r.get(string_key) == b"new" and 0 < r.ttl(string_key) <= 100
    assert r.hgetall(hash_key) == {b"b": b"1"}
    assert r.lrange(list_key, 0, -1) == [b"y"]


def test_deleting_many_keys_at_once(session, prefix):
    """On a cluster they live in different slots, on different nodes."""
    _, opened = session
    keys = [f"{prefix}{i}".encode() for i in range(KEY_COUNT)]
    for key in keys:
        opened.client.set(key, 1)

    assert delete_keys(opened.client, keys[1:]) == KEY_COUNT - 1

    assert _all_keys(opened.client, f"{prefix}*") == keys[:1]


def test_rename_key(session, prefix):
    _, opened = session
    r = opened.client
    old, new = f"{prefix}{{same}}old".encode(), f"{prefix}{{same}}new".encode()  # same cluster slot
    r.set(old, 1)
    assert r.renamenx(old, new)
    assert r.get(new) == b"1"


def test_rename_across_cluster_slots_explains_hash_tags(session, prefix):
    kind, opened = session
    r = opened.client
    old, new = f"{prefix}slot-a".encode(), f"{prefix}slot-b".encode()  # no hash tag: different slots
    assert key_slot(old) != key_slot(new)
    r.set(old, 1)
    if kind != "cluster":
        assert rename_key(r, old, new)
        return
    with pytest.raises(CrossSlotError, match="hash tag"):
        rename_key(r, old, new)
    assert r.get(old) == b"1"


def test_other_dbs_are_separate(session, prefix):
    kind, opened = session
    if kind == "cluster":
        with pytest.raises(ValueError, match="only serves db 0"):
            opened.client_for_db(1)
        return
    key = f"{prefix}db1-only"
    opened.client_for_db(1).set(key, 1)
    try:
        assert opened.client_for_db(1).get(key) == b"1"
        assert opened.client.get(key) is None
    finally:
        opened.client_for_db(1).delete(key)


def test_read_only_session_reads_everything_and_writes_nothing(deployment, session, prefix):
    _, conn = deployment
    _, writable = session
    types = ("string", "list", "hash", "set", "zset", "stream")
    for key_type in types:
        create_key(writable.client, f"{prefix}{key_type}", key_type)
    conn.readonly = True

    server = connect_and_describe(conn)
    try:
        r = server.session.client
        assert server.info["redis_version"]
        assert len(_all_keys(r, f"{prefix}*")) == len(types)
        for key_type in types:
            assert load_content(r, f"{prefix}{key_type}".encode(), view="Raw").key_type == key_type
        with pytest.raises(ReadOnlyError):
            r.delete(f"{prefix}string")
        with pytest.raises(ReadOnlyError):
            get_handler("list").delete_row(r, f"{prefix}list".encode(), 0, (b"New List",))
    finally:
        server.session.close()
    assert len(_all_keys(writable.client, f"{prefix}*")) == len(types)


def test_wrong_password_is_reported_with_the_reason(deployment):
    kind, conn = deployment
    if kind == "sentinel":
        conn.sentinel_redis_node_password = "wrong"
    else:
        conn.password = "wrong"
    with pytest.raises(ConnectError) as error:
        open_redis_session(conn)
    message = str(error.value).lower()
    assert f":{conn.port}" in message
    assert "password" in message or "auth" in message


@pytest.fixture
def acl_user(deployment, session):
    """An ACL user on every node, and the deployment's Connection logging in as that user."""
    kind, conn = deployment
    if kind == "sentinel":
        pytest.skip("the dialog has no user name for the nodes behind a sentinel")
    _, opened = session
    everywhere = {"target_nodes": RedisCluster.ALL_NODES} if kind == "cluster" else {}
    name = f"it-{uuid.uuid4().hex[:8]}"
    opened.client.execute_command("ACL SETUSER", name, "on", ">user-secret", "~*", "&*", "+@all", **everywhere)
    conn.username, conn.password = name, "user-secret"
    yield kind, conn
    opened.client.execute_command("ACL DELUSER", name, **everywhere)


@pytest.mark.parametrize("readonly", [False, True])
def test_logging_in_as_an_acl_user(acl_user, session, readonly):
    kind, conn = acl_user
    conn.readonly = readonly
    server = connect_and_describe(conn)
    try:
        clients = [server.session.client] + ([] if kind == "cluster" else [server.session.client_for_db(1)])
        for client in clients:
            client.ping()
        # Asked by the administrator: a read-only client may not send ACL WHOAMI itself.
        _, admin = session
        nodes = {"target_nodes": RedisCluster.ALL_NODES} if kind == "cluster" else {}
        listed = admin.client.execute_command("CLIENT LIST", **nodes)
        users = [c["user"] for reply in (listed.values() if kind == "cluster" else [listed]) for c in reply]
        assert users.count(conn.username) >= len(clients)
    finally:
        server.session.close()


def test_unknown_username_is_refused_despite_the_default_users_password(deployment):
    kind, conn = deployment
    if kind == "sentinel":
        pytest.skip("the dialog has no user name for the nodes behind a sentinel")
    conn.username = "nobody"
    with pytest.raises(ConnectError):
        open_redis_session(conn)


def test_mutual_tls_without_client_cert_is_refused(tls_mutual):
    conn = connection(
        port=tls_mutual.port, password=tls_mutual.password, ssl=True, ssl_authority=str(tls_mutual.files.ca)
    )
    with pytest.raises(ConnectError):
        open_redis_session(conn)


def test_untrusted_server_certificate_is_refused(tls_one_way):
    conn = connection(port=tls_one_way.port, password=tls_one_way.password, ssl=True)  # no CA: not trusted
    with pytest.raises(ConnectError, match="certificate"):
        open_redis_session(conn)
