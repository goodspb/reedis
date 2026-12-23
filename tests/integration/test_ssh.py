"""SSH tunnels: really used, failures reported, released on disconnect (the shared tests also run over SSH)."""

import socket
import time

import pytest

from core.redis_handler import ConnectError, open_redis_session
from tests.integration.conftest import ssh_connection
from tests.integration.servers import free_port

RELEASE_TIMEOUT_SECONDS = 5


def _accepts(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
        return True
    except OSError:
        return False


def test_traffic_goes_through_the_tunnel(ssh):
    gateway, target = ssh
    before = len(gateway.forwards)
    session = open_redis_session(ssh_connection(gateway, target, ssh_password=gateway.password))
    try:
        assert session.tunnel is not None
        local_port = session.tunnel.local_bind_port
        assert session.tunnel.local_bind_host == "127.0.0.1"
        assert session.client.connection_pool.connection_kwargs["port"] == local_port != target.port
        assert ("127.0.0.1", target.port) in gateway.forwards[before:]
    finally:
        session.close()


def test_closing_the_session_closes_the_tunnel(ssh):
    gateway, target = ssh
    session = open_redis_session(ssh_connection(gateway, target, ssh_password=gateway.password))
    local_port = session.tunnel.local_bind_port
    assert _accepts(local_port)

    session.close()

    deadline = time.monotonic() + RELEASE_TIMEOUT_SECONDS
    while _accepts(local_port) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _accepts(local_port)


def test_wrong_ssh_password_is_reported(ssh):
    gateway, target = ssh
    with pytest.raises(ConnectError, match=f"127.0.0.1:{target.port}"):
        open_redis_session(ssh_connection(gateway, target, ssh_password="wrong"))


def test_wrong_key_passphrase_is_reported(ssh):
    """Regression: without ssh-agent keys to fall back on, this used to escape as sshtunnel's ValueError."""
    gateway, target = ssh
    conn = ssh_connection(gateway, target, ssh_private_key=str(gateway.key_file), ssh_passphrase="wrong")
    with pytest.raises(ConnectError, match="private key.*Incorrect password"):
        open_redis_session(conn)


def test_unreachable_ssh_host_is_reported(ssh):
    gateway, target = ssh
    conn = ssh_connection(gateway, target, ssh_password=gateway.password)
    conn.ssh_port = str(free_port())  # nothing listens there
    with pytest.raises(ConnectError):
        open_redis_session(conn)
