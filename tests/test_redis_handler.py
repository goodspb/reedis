import redis

from core import redis_handler
from tests.conftest import FAKE_DB_COUNT, make_connection


def test_get_dbs_reads_config(fake_redis):
    assert redis_handler.get_dbs(fake_redis) == FAKE_DB_COUNT


def test_get_keys_returns_decoded_keys(fake_redis):
    fake_redis.mset({"user:1": "a", "user:2": "b", "order:1": "c"})

    cursor, keys = redis_handler.get_keys(fake_redis, 0, "user:*", 1000)

    assert cursor == 0
    assert sorted(keys) == ["user:1", "user:2"]


def test_get_keys_empty_match_means_all(fake_redis):
    fake_redis.mset({"a": 1, "b": 2})
    _, keys = redis_handler.get_keys(fake_redis, 0, "", 1000)
    assert sorted(keys) == ["a", "b"]


def test_get_keys_paginates_until_cursor_zero(fake_redis):
    fake_redis.mset({f"k{i}": i for i in range(250)})

    seen, cursor = [], 0
    while True:
        cursor, keys = redis_handler.get_keys(fake_redis, cursor, "*", 100)
        seen.extend(keys)
        if cursor == 0:
            break

    assert len(set(seen)) == 250


def test_get_redis_connection_success(monkeypatch, fake_redis):
    captured = {}

    def fake_ctor(**kwargs):
        captured.update(kwargs)
        return fake_redis

    monkeypatch.setattr(redis_handler.redis, "Redis", fake_ctor)

    ok, r = redis_handler.get_redis_connection(make_connection(host="h", port=7000, password=""))

    assert (ok, r) == (True, fake_redis)
    assert captured["host"] == "h"
    assert captured["port"] == 7000
    assert captured["password"] is None  # empty string must not be sent as AUTH


def test_get_redis_connection_unreachable(monkeypatch):
    class Unreachable:
        def __init__(self, **kwargs):
            pass

        def ping(self):
            raise redis.ConnectionError("refused")

    monkeypatch.setattr(redis_handler.redis, "Redis", Unreachable)

    assert redis_handler.get_redis_connection(make_connection()) == (False, None)


def test_get_redis_connection_other_redis_error(monkeypatch):
    class AuthFails:
        def __init__(self, **kwargs):
            pass

        def ping(self):
            raise redis.AuthenticationError("bad password")

    monkeypatch.setattr(redis_handler.redis, "Redis", AuthFails)

    assert redis_handler.get_redis_connection(make_connection()) == (False, None)


def test_cluster_flag_uses_redis_cluster(monkeypatch, fake_redis):
    monkeypatch.setattr(redis_handler, "RedisCluster", lambda **kw: fake_redis)
    ok, r = redis_handler.get_redis_connection(make_connection(cluster=True))
    assert ok and r is fake_redis


class _FakeTunnel:
    instances: list[_FakeTunnel] = []

    def __init__(self, ssh_address, **kwargs):
        self.ssh_address = ssh_address
        self.kwargs = kwargs
        self.local_bind_host = "127.0.0.1"
        self.local_bind_port = 50000
        _FakeTunnel.instances.append(self)

    def start(self):
        pass


def test_ssh_connection_redirects_through_local_tunnel(monkeypatch, fake_redis):
    _FakeTunnel.instances.clear()
    captured = {}
    monkeypatch.setattr(redis_handler.sshtunnel, "SSHTunnelForwarder", _FakeTunnel)
    monkeypatch.setattr(redis_handler.redis, "Redis", lambda **kw: captured.update(kw) or fake_redis)

    conn = make_connection(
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
    ok, _ = redis_handler.get_redis_connection(conn)

    tunnel = _FakeTunnel.instances[0]
    assert ok
    assert tunnel.ssh_address == ("bastion", 22)
    assert tunnel.kwargs["remote_bind_address"] == ("10.0.0.5", 6379)
    assert tunnel.kwargs["ssh_pkey"] is None
    assert (captured["host"], captured["port"]) == ("127.0.0.1", 50000)


def test_ssh_tunnel_failure_returns_false(monkeypatch):
    class Broken(_FakeTunnel):
        def start(self):
            raise redis_handler.sshtunnel.BaseSSHTunnelForwarderError("no route")

    monkeypatch.setattr(redis_handler.sshtunnel, "SSHTunnelForwarder", Broken)
    conn = make_connection(ssh=True, ssh_host="bastion", ssh_port="22")

    assert redis_handler.get_redis_connection(conn) == (False, None)


def test_sentinel_uses_master_for(monkeypatch, fake_redis):
    calls = {}

    class FakeSentinel:
        def __init__(self, nodes):
            calls["nodes"] = nodes

        def master_for(self, name, password=None):
            calls["master"] = (name, password)
            return fake_redis

    monkeypatch.setattr(redis_handler, "Sentinel", FakeSentinel)
    conn = make_connection(
        host="s1", port=26379, sentinel=True, sentinel_master_group_name="mymaster", sentinel_redis_node_password="pw"
    )

    ok, r = redis_handler.get_redis_connection(conn)

    assert ok and r is fake_redis
    assert calls == {"nodes": [("s1", 26379)], "master": ("mymaster", "pw")}


def test_sshtunnel_loads_private_keys_with_installed_paramiko(tmp_path):
    """Regression: sshtunnel 0.4.0 crashed on paramiko 4+ (removed DSSKey) while loading keys."""
    import paramiko

    paramiko.RSAKey.generate(2048).write_private_key_file(str(tmp_path / "id_rsa"))

    keys = redis_handler.sshtunnel.SSHTunnelForwarder.get_keys(allow_agent=False, host_pkey_directories=[str(tmp_path)])

    assert [type(k) for k in keys] == [paramiko.RSAKey]
