import paramiko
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
    init_error: Exception | None = None

    def __init__(self, ssh_address, **kwargs):
        if self.init_error:
            raise self.init_error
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
def tunnel_cls(monkeypatch, ssh_probe):
    _FakeTunnel.instances.clear()
    _FakeTunnel.start_error = None
    _FakeTunnel.init_error = None
    monkeypatch.setattr(redis_handler.sshtunnel, "SSHTunnelForwarder", _FakeTunnel)
    return _FakeTunnel


class _ProbeSocket:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


@pytest.fixture
def ssh_probe(monkeypatch):
    """Patch the reachability check before the tunnel; set ssh_probe.error to make the SSH host unreachable."""

    class Probe:
        error: Exception | None = None
        calls: list = []
        sockets: list = []

        def __call__(self, address, timeout):
            self.calls.append((address, timeout))
            if self.error:
                raise self.error
            sock = _ProbeSocket()
            self.sockets.append(sock)
            return sock

    probe = Probe()
    probe.calls, probe.sockets = [], []
    monkeypatch.setattr(redis_handler.socket, "create_connection", probe)
    return probe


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
def test_open_session_failure_raises_connect_error_with_reason_and_closes_client(clients, error):
    clients.ping_error = error

    with pytest.raises(redis_handler.ConnectError, match=str(error)) as raised:
        redis_handler.open_redis_session(make_connection(host="h", port=7000))

    assert "h:7000" in str(raised.value)
    assert clients.created[0].closed


@pytest.mark.parametrize(("typed", "sent"), [("alice", "alice"), ("", None), (None, None)])
def test_username_is_sent(clients, typed, sent):
    """Regression: it was ignored, so ACL users were logged in as "default" or refused."""
    session = redis_handler.open_redis_session(make_connection(username=typed, password="pw"))

    assert session.client.kwargs["username"] == sent
    assert session.client_for_db(1).kwargs["username"] == sent


def test_cluster_flag_uses_redis_cluster_without_db(monkeypatch):
    calls = []

    def cluster(**kwargs):
        calls.append(kwargs)
        return _Client()

    monkeypatch.setattr(redis_handler, "RedisCluster", cluster)
    session = redis_handler.open_redis_session(make_connection(cluster=True, password="pw"))

    assert session is not None
    assert "db" not in calls[0]  # RedisCluster rejects db outright: cluster mode only has db 0
    assert calls[0]["password"] == "pw"


def test_ssl_authority_file_is_used_as_the_ca_bundle(clients):
    conn = make_connection(ssl=True, ssl_authority="/certs/ca.crt", ssl_public_key="/c.crt", ssl_private_key="/c.key")
    redis_handler.open_redis_session(conn)

    kwargs = clients.created[0].kwargs
    assert kwargs["ssl_ca_certs"] == "/certs/ca.crt"  # a file; ssl_ca_path would expect a directory
    assert "ssl_ca_path" not in kwargs
    assert (kwargs["ssl_certfile"], kwargs["ssl_keyfile"]) == ("/c.crt", "/c.key")


def test_plain_connection_sends_no_ssl_options(clients):
    redis_handler.open_redis_session(make_connection())
    assert not any(k.startswith("ssl_") for k in clients.created[0].kwargs)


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
    assert tunnel.kwargs["local_bind_address"] == ("127.0.0.1", 0)
    client = clients.created[0]
    assert (client.kwargs["host"], client.kwargs["port"]) == ("127.0.0.1", 50000)


def test_ssh_tunnel_threads_are_daemons(tunnel_cls, clients):
    """Non-daemon tunnel threads keep the process alive after the window closes."""
    redis_handler.open_redis_session(_ssh_connection())

    tunnel = tunnel_cls.instances[0]
    assert tunnel.daemon_forward_servers is True
    assert tunnel.daemon_transport is True


def test_ssh_tunnel_start_failure_raises_connect_error(tunnel_cls, clients):
    tunnel_cls.start_error = redis_handler.sshtunnel.BaseSSHTunnelForwarderError("no route")

    with pytest.raises(redis_handler.ConnectError):
        redis_handler.open_redis_session(_ssh_connection())
    assert clients.created == []


@pytest.fixture(scope="module")
def key_file(tmp_path_factory):
    """An RSA private key protected by the passphrase "right"."""
    path = tmp_path_factory.mktemp("ssh") / "id_rsa"
    paramiko.RSAKey.generate(2048).write_private_key_file(str(path), password="right")
    return path


def test_ssh_private_key_is_loaded_with_its_passphrase(tunnel_cls, clients, key_file):
    redis_handler.open_redis_session(_ssh_connection(ssh_private_key=str(key_file), ssh_passphrase="right"))

    assert isinstance(tunnel_cls.instances[0].kwargs["ssh_pkey"], paramiko.PKey)


@pytest.mark.parametrize("passphrase", ["wrong", ""], ids=["wrong", "missing"])
def test_unreadable_ssh_private_key_says_so(tunnel_cls, clients, key_file, passphrase):
    """Regression: a wrong passphrase used to surface as sshtunnel's ValueError, or as an auth failure."""
    conn = _ssh_connection(ssh_private_key=str(key_file), ssh_passphrase=passphrase)

    with pytest.raises(redis_handler.ConnectError, match="private key"):
        redis_handler.open_redis_session(conn)
    assert tunnel_cls.instances == []


def test_missing_ssh_private_key_file_says_so(tunnel_cls, clients, tmp_path):
    conn = _ssh_connection(ssh_private_key=str(tmp_path / "nope"))

    with pytest.raises(redis_handler.ConnectError, match="private key"):
        redis_handler.open_redis_session(conn)


def test_ssh_tunnel_refusing_its_settings_raises_connect_error(tunnel_cls, clients):
    tunnel_cls.init_error = ValueError("No password or public key available!")

    with pytest.raises(redis_handler.ConnectError, match="No password"):
        redis_handler.open_redis_session(_ssh_connection(ssh_password=""))


def test_ssh_host_is_probed_with_the_configured_timeout(tunnel_cls, clients, ssh_probe):
    redis_handler.open_redis_session(_ssh_connection(ssh_timeout=7))

    assert ssh_probe.calls == [(("bastion", 22), 7)]
    assert ssh_probe.sockets[0].closed
    assert tunnel_cls.instances[0].started


@pytest.mark.parametrize("timeout", [None, 0, -3])
def test_missing_ssh_timeout_falls_back_to_the_default(tunnel_cls, clients, ssh_probe, timeout):
    redis_handler.open_redis_session(_ssh_connection(ssh_timeout=timeout))

    assert ssh_probe.calls[0][1] == redis_handler.DEFAULT_SSH_TIMEOUT_SECONDS


def test_silent_ssh_host_times_out_with_a_clear_reason(tunnel_cls, clients, ssh_probe):
    """Regression: a firewalled SSH host used to block for the OS connect timeout (minutes)."""
    ssh_probe.error = TimeoutError("timed out")

    with pytest.raises(redis_handler.ConnectError, match=r"SSH host bastion:22 did not answer within 7 s"):
        redis_handler.open_redis_session(_ssh_connection(ssh_timeout=7))
    assert tunnel_cls.instances == []


def test_refusing_ssh_host_names_the_ssh_host(tunnel_cls, clients, ssh_probe):
    ssh_probe.error = ConnectionRefusedError(61, "Connection refused")

    with pytest.raises(redis_handler.ConnectError, match=r"SSH host bastion:22.*Connection refused"):
        redis_handler.open_redis_session(_ssh_connection())
    assert tunnel_cls.instances == []


def test_ssh_tunnel_stopped_when_redis_ping_fails(tunnel_cls, clients):
    """Regression: the tunnel used to leak when it came up but Redis was unreachable."""
    clients.ping_error = redis.ConnectionError("refused")

    with pytest.raises(redis_handler.ConnectError):
        redis_handler.open_redis_session(_ssh_connection())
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
    def unreachable(conn):
        raise redis_handler.ConnectError("Can not connect to h:1: refused")

    monkeypatch.setattr(redis_handler, "open_redis_session", unreachable)
    with pytest.raises(redis_handler.ConnectError, match="refused"):
        redis_handler.connect_and_describe(make_connection())


def test_connect_and_describe_closes_session_if_describe_fails(monkeypatch):
    class InfoFails(_Client):
        def info(self, *a):
            raise redis.ConnectionError("dropped")

    session = redis_handler.RedisSession(client=InfoFails())
    monkeypatch.setattr(redis_handler, "open_redis_session", lambda conn: session)

    with pytest.raises(redis.ConnectionError):
        redis_handler.connect_and_describe(make_connection())
    assert session.closed


# --- cluster key listing ------------------------------------------------------------------------


class _FakeCluster(redis_handler.RedisCluster):
    """Two primaries with their own SCAN cursors, shaped like redis-py's cluster SCAN replies."""

    def __init__(self, keys_by_node: dict[str, list[bytes]], page: int):
        self.keys_by_node = keys_by_node
        self.page = page
        self.calls = []

    def get_node(self, node_name=None, **kwargs):
        return node_name

    def _scan_node(self, name, cursor):
        keys = self.keys_by_node[name][cursor : cursor + self.page]
        following = cursor + self.page
        return (following if following < len(self.keys_by_node[name]) else 0), keys

    def scan(self, cursor=0, match=None, count=None, target_nodes=None, **kwargs):
        self.calls.append((cursor, target_nodes))
        nodes = [target_nodes] if target_nodes else list(self.keys_by_node)
        cursors, keys = {}, []
        for name in nodes:
            cursors[name], page = self._scan_node(name, cursor)
            keys += page
        return cursors, keys


def test_get_keys_pages_through_every_cluster_node():
    cluster = _FakeCluster({"a:1": [b"a1", b"a2", b"a3"], "b:2": [b"b1", b"b2", b"b3", b"b4", b"b5"]}, page=2)

    cursor, seen, pages = 0, [], 0
    while True:
        cursor, keys = redis_handler.get_keys(cluster, cursor, "*", 2)
        seen += keys
        pages += 1
        if cursor == 0:
            break
        assert pages < 10, "never finished"

    assert sorted(seen) == [b"a1", b"a2", b"a3", b"b1", b"b2", b"b3", b"b4", b"b5"]
    assert pages == 3
    assert cluster.calls[0] == (0, None)  # first page: every primary at once
    assert all(target for _, target in cluster.calls[1:])  # then only nodes with keys left


def test_cluster_cursor_is_immutable():
    cluster = _FakeCluster({"a:1": [b"a1", b"a2", b"a3"]}, page=2)
    cursor, _ = redis_handler.get_keys(cluster, 0, "*", 2)
    assert cursor == (("a:1", 2),)
