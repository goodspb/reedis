import pytest
import redis

from core import redis_handler
from tests.conftest import FAKE_DB_COUNT, make_connection


def test_get_dbs_reads_config(fake_redis):
    assert redis_handler.get_dbs(fake_redis) == FAKE_DB_COUNT


def test_get_keys_returns_raw_keys(fake_redis):
    fake_redis.mset({"user:1": "a", "user:2": "b", "order:1": "c"})

    cursor, keys = redis_handler.get_keys(fake_redis, 0, "user:*", 1000)

    assert cursor == 0
    assert sorted(keys) == [b"user:1", b"user:2"]


def test_get_keys_empty_match_means_all(fake_redis):
    fake_redis.mset({"a": 1, "b": 2})
    _, keys = redis_handler.get_keys(fake_redis, 0, "", 1000)
    assert sorted(keys) == [b"a", b"b"]


def test_get_keys_keeps_binary_keys(fake_redis):
    fake_redis.set(b"\xff\xfe", 1)
    _, keys = redis_handler.get_keys(fake_redis, 0, "*", 1000)
    assert keys == [b"\xff\xfe"]


def test_get_keys_paginates_until_cursor_zero(fake_redis):
    fake_redis.mset({f"k{i}": i for i in range(250)})

    seen, cursor = [], 0
    while True:
        cursor, keys = redis_handler.get_keys(fake_redis, cursor, "*", 100)
        seen.extend(keys)
        if cursor == 0:
            break

    assert len(set(seen)) == 250


class _Client:
    """Minimal redis client double recording ping/close calls."""

    def __init__(self, ping_error: Exception | None = None, **kwargs):
        self.kwargs = kwargs
        self.ping_error = ping_error
        self.closed = False

    def ping(self):
        if self.ping_error:
            raise self.ping_error
        return True

    def close(self):
        self.closed = True


class _FakeTunnel:
    instances: list[_FakeTunnel] = []
    start_error: Exception | None = None

    def __init__(self, ssh_address, **kwargs):
        self.ssh_address = ssh_address
        self.kwargs = kwargs
        self.local_bind_host = "127.0.0.1"
        self.local_bind_port = 50000
        self.daemon_forward_servers = False
        self.daemon_transport = False
        self.started = False
        self.stopped = False
        _FakeTunnel.instances.append(self)

    def start(self):
        if self.start_error:
            raise self.start_error
        self.started = True

    def stop(self, force=False):
        self.stopped = True


@pytest.fixture
def tunnel_cls(monkeypatch):
    _FakeTunnel.instances.clear()
    _FakeTunnel.start_error = None
    monkeypatch.setattr(redis_handler.sshtunnel, "SSHTunnelForwarder", _FakeTunnel)
    return _FakeTunnel


@pytest.fixture
def clients(monkeypatch):
    """Patch redis.Redis; set clients.ping_error to make the next client fail its ping."""
    created: list[_Client] = []

    class Factory:
        ping_error: Exception | None = None

        def __call__(self, **kwargs):
            client = _Client(ping_error=self.ping_error, **kwargs)
            created.append(client)
            return client

    factory = Factory()
    factory.created = created
    monkeypatch.setattr(redis_handler.redis, "Redis", factory)
    return factory


def _ssh_connection(**overrides):
    fields = dict(
        host="10.0.0.5",
        port=6379,
        ssh=True,
        ssh_host="bastion",
        ssh_port="22",
        ssh_username="u",
        ssh_password="p",
        ssh_private_key="",
        ssh_passphrase="",
    )
    return make_connection(**(fields | overrides))


# --- opening ----------------------------------------------------------------------------------


def test_open_session_success(clients):
    session = redis_handler.open_redis_session(make_connection(host="h", port=7000, password=""))

    client = clients.created[0]
    assert session.client is client
    assert session.tunnel is None
    assert (client.kwargs["host"], client.kwargs["port"]) == ("h", 7000)
    assert client.kwargs["password"] is None  # empty string must not be sent as AUTH


@pytest.mark.parametrize("error", [redis.ConnectionError("refused"), redis.AuthenticationError("bad password")])
def test_open_session_ping_failure_returns_none_and_closes_client(clients, error):
    clients.ping_error = error

    assert redis_handler.open_redis_session(make_connection()) is None
    assert clients.created[0].closed


def test_cluster_flag_uses_redis_cluster(monkeypatch):
    client = _Client()
    monkeypatch.setattr(redis_handler, "RedisCluster", lambda **kw: client)
    session = redis_handler.open_redis_session(make_connection(cluster=True))
    assert session.client is client


def test_sentinel_uses_master_for(monkeypatch):
    calls = {}
    client = _Client()

    class FakeSentinel:
        def __init__(self, nodes, sentinel_kwargs=None):
            calls["nodes"] = nodes
            calls["sentinel_timeouts"] = sentinel_kwargs

        def master_for(self, name, password=None, db=0, **kwargs):
            calls.setdefault("master", []).append((name, password, db))
            return client

    monkeypatch.setattr(redis_handler, "Sentinel", FakeSentinel)
    conn = make_connection(
        host="s1", port=26379, sentinel=True, sentinel_master_group_name="mymaster", sentinel_redis_node_password="pw"
    )

    session = redis_handler.open_redis_session(conn)
    session.client_for_db(2)

    assert session.client is client
    assert calls["nodes"] == [("s1", 26379)]
    assert calls["master"] == [("mymaster", "pw", 0), ("mymaster", "pw", 2)]
    assert calls["sentinel_timeouts"]["socket_timeout"] == redis_handler.COMMAND_TIMEOUT_SECONDS


# --- SSH tunnel -------------------------------------------------------------------------------


def test_ssh_session_redirects_through_local_tunnel(tunnel_cls, clients):
    session = redis_handler.open_redis_session(_ssh_connection())

    tunnel = tunnel_cls.instances[0]
    assert session.tunnel is tunnel
    assert tunnel.ssh_address == ("bastion", 22)
    assert tunnel.kwargs["remote_bind_address"] == ("10.0.0.5", 6379)
    assert tunnel.kwargs["ssh_pkey"] is None
    client = clients.created[0]
    assert (client.kwargs["host"], client.kwargs["port"]) == ("127.0.0.1", 50000)


def test_ssh_tunnel_threads_are_daemons(tunnel_cls, clients):
    """Non-daemon tunnel threads keep the process alive after the window closes."""
    redis_handler.open_redis_session(_ssh_connection())

    tunnel = tunnel_cls.instances[0]
    assert tunnel.daemon_forward_servers is True
    assert tunnel.daemon_transport is True


def test_ssh_tunnel_start_failure_returns_none(tunnel_cls, clients):
    tunnel_cls.start_error = redis_handler.sshtunnel.BaseSSHTunnelForwarderError("no route")

    assert redis_handler.open_redis_session(_ssh_connection()) is None
    assert clients.created == []


def test_ssh_tunnel_stopped_when_redis_ping_fails(tunnel_cls, clients):
    """Regression: the tunnel used to leak when it came up but Redis was unreachable."""
    clients.ping_error = redis.ConnectionError("refused")

    assert redis_handler.open_redis_session(_ssh_connection()) is None
    assert tunnel_cls.instances[0].stopped
    assert clients.created[0].closed


# --- closing ----------------------------------------------------------------------------------


def test_close_releases_client_and_tunnel(tunnel_cls, clients):
    session = redis_handler.open_redis_session(_ssh_connection())

    session.close()

    assert clients.created[0].closed
    assert tunnel_cls.instances[0].stopped
    assert session.closed


def test_close_is_idempotent():
    client = _Client()
    session = redis_handler.RedisSession(client=client)
    session.close()
    client.closed = False

    session.close()

    assert client.closed is False


def test_close_stops_tunnel_even_if_client_close_fails():
    class ExplodingClient(_Client):
        def close(self):
            raise redis.ConnectionError("already gone")

    tunnel = _FakeTunnel(("bastion", 22))
    session = redis_handler.RedisSession(client=ExplodingClient(), tunnel=tunnel)

    session.close()

    assert tunnel.stopped
    assert session.closed


def test_sshtunnel_loads_private_keys_with_installed_paramiko(tmp_path):
    """Regression: sshtunnel 0.4.0 crashed on paramiko 4+ (removed DSSKey) while loading keys."""
    import paramiko

    paramiko.RSAKey.generate(2048).write_private_key_file(str(tmp_path / "id_rsa"))

    keys = redis_handler.sshtunnel.SSHTunnelForwarder.get_keys(allow_agent=False, host_pkey_directories=[str(tmp_path)])

    assert [type(k) for k in keys] == [paramiko.RSAKey]


def test_unexpected_error_is_raised_after_cleanup(tunnel_cls, clients):
    """Bugs must surface, but never at the cost of leaking the tunnel."""
    clients.ping_error = ValueError("bug")

    with pytest.raises(ValueError, match="bug"):
        redis_handler.open_redis_session(_ssh_connection())

    assert tunnel_cls.instances[0].stopped
    assert clients.created[0].closed


def test_close_survives_tunnel_stop_failure(caplog):
    class StuckTunnel(_FakeTunnel):
        def stop(self, force=False):
            raise OSError("socket already closed")

    client = _Client()
    session = redis_handler.RedisSession(client=client, tunnel=StuckTunnel(("bastion", 22)))

    session.close()

    assert client.closed
    assert session.closed
    assert "ssh tunnel" in caplog.text


# --- per-database clients ---------------------------------------------------------------------


def test_client_for_db_uses_factory_and_caches():
    created = {}

    def factory(db):
        created[db] = _Client(db=db)
        return created[db]

    base = _Client()
    session = redis_handler.RedisSession(client=base, client_factory=factory)

    assert session.client_for_db(0) is base
    db3 = session.client_for_db(3)
    assert db3 is created[3]
    assert session.client_for_db(3) is db3
    assert list(created) == [3]


def test_close_also_closes_per_db_clients():
    clients = []

    def factory(db):
        clients.append(_Client())
        return clients[-1]

    session = redis_handler.RedisSession(client=_Client(), client_factory=factory)
    session.client_for_db(1)
    session.client_for_db(2)

    session.close()

    assert all(c.closed for c in clients)


def test_client_for_db_without_factory_only_serves_db0():
    session = redis_handler.RedisSession(client=_Client())
    assert session.client_for_db(0) is session.client
    with pytest.raises(ValueError, match="db 2"):
        session.client_for_db(2)


def test_plain_session_factory_builds_db_specific_clients(clients):
    session = redis_handler.open_redis_session(make_connection(host="h", port=7000))

    other = session.client_for_db(5)

    assert other.kwargs["db"] == 5
    assert (other.kwargs["host"], other.kwargs["port"]) == ("h", 7000)


def test_clients_have_network_timeouts(clients):
    redis_handler.open_redis_session(make_connection())
    kwargs = clients.created[0].kwargs
    assert kwargs["socket_connect_timeout"] == redis_handler.CONNECT_TIMEOUT_SECONDS
    assert kwargs["socket_timeout"] == redis_handler.COMMAND_TIMEOUT_SECONDS


def test_get_dbs_falls_back_when_config_is_disabled():
    import fakeredis

    plain = fakeredis.FakeRedis()  # no CONFIG GET, like many managed Redis services
    plain.info = lambda section=None: {"db0": {"keys": 1}, "db20": {"keys": 3}}

    assert redis_handler.get_dbs(plain) == 21  # highest db in INFO keyspace + 1


def test_get_dbs_fallback_defaults_to_16():
    import fakeredis

    assert redis_handler.get_dbs(fakeredis.FakeRedis()) == 16


def test_cluster_reports_single_db(monkeypatch):
    class FakeCluster:
        pass

    monkeypatch.setattr(redis_handler, "RedisCluster", FakeCluster)
    assert redis_handler.get_dbs(FakeCluster()) == 1


def test_connect_and_describe_returns_info_and_db_count(monkeypatch, fake_redis):
    session = redis_handler.RedisSession(client=fake_redis)
    monkeypatch.setattr(redis_handler, "open_redis_session", lambda conn: session)

    connected = redis_handler.connect_and_describe(make_connection())

    assert connected.session is session
    assert "redis_version" in connected.info
    assert connected.db_count == 16


def test_connect_and_describe_unreachable(monkeypatch):
    monkeypatch.setattr(redis_handler, "open_redis_session", lambda conn: None)
    assert redis_handler.connect_and_describe(make_connection()) is None


def test_connect_and_describe_closes_session_if_describe_fails(monkeypatch):
    class InfoFails(_Client):
        def info(self, *a):
            raise redis.ConnectionError("dropped")

    session = redis_handler.RedisSession(client=InfoFails())
    monkeypatch.setattr(redis_handler, "open_redis_session", lambda conn: session)

    with pytest.raises(redis.ConnectionError):
        redis_handler.connect_and_describe(make_connection())
    assert session.closed
