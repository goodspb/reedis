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
        def __init__(self, nodes):
            calls["nodes"] = nodes

        def master_for(self, name, password=None):
            calls["master"] = (name, password)
            return client

    monkeypatch.setattr(redis_handler, "Sentinel", FakeSentinel)
    conn = make_connection(
        host="s1", port=26379, sentinel=True, sentinel_master_group_name="mymaster", sentinel_redis_node_password="pw"
    )

    session = redis_handler.open_redis_session(conn)

    assert session.client is client
    assert calls == {"nodes": [("s1", 26379)], "master": ("mymaster", "pw")}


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
