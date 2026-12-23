import logging
from dataclasses import dataclass, field

import redis
import sshtunnel
from redis.cluster import RedisCluster
from redis.exceptions import RedisClusterException
from redis.sentinel import Sentinel

from core.database_handler import Connection

logger = logging.getLogger(__name__)

# Failures that mean "could not connect" (reported to the user) rather than a bug.
CONNECT_ERRORS = (redis.RedisError, RedisClusterException, OSError)


@dataclass
class RedisSession:
    """An open Redis client plus the SSH tunnel it runs through, released together by close()."""

    client: redis.Redis
    tunnel: sshtunnel.SSHTunnelForwarder | None = None
    _closed: bool = field(default=False, init=False, repr=False)

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        """Release the client's connections, then the tunnel. Safe to call more than once."""
        if self._closed:
            return
        self._closed = True
        _close_client(self.client)
        if self.tunnel is not None:
            _stop_tunnel(self.tunnel)


def _close_client(client) -> None:
    try:
        client.close()
    except Exception:
        logger.warning("error while closing redis client", exc_info=True)


def _stop_tunnel(tunnel: sshtunnel.SSHTunnelForwarder) -> None:
    try:
        tunnel.stop()
    except Exception:
        logger.warning("error while stopping ssh tunnel", exc_info=True)


def _start_tunnel(connection: Connection) -> sshtunnel.SSHTunnelForwarder:
    tunnel = sshtunnel.SSHTunnelForwarder(
        (connection.ssh_host, int(connection.ssh_port)),
        ssh_username=connection.ssh_username,
        ssh_password=connection.ssh_password,
        ssh_pkey=connection.ssh_private_key or None,
        ssh_private_key_password=connection.ssh_passphrase or None,
        remote_bind_address=(connection.host, int(connection.port)),
    )
    # Non-daemon threads would keep the process alive if the tunnel is ever left running.
    tunnel.daemon_forward_servers = True
    tunnel.daemon_transport = True
    tunnel.start()
    return tunnel


def _create_client(connection: Connection, host: str, port: int):
    if connection.sentinel:
        sentinel = Sentinel([(host, port)])
        return sentinel.master_for(
            connection.sentinel_master_group_name, password=connection.sentinel_redis_node_password
        )
    client_cls = RedisCluster if connection.cluster else redis.Redis
    return client_cls(
        host=host,
        port=port,
        db=0,
        password=connection.password or None,
        ssl=connection.ssl,
        ssl_keyfile=connection.ssl_private_key or None,
        ssl_certfile=connection.ssl_public_key or None,
        ssl_ca_path=connection.ssl_authority or None,
    )


def open_redis_session(connection: Connection) -> RedisSession | None:
    """Connect (through an SSH tunnel if configured) and ping. Returns None if Redis is unreachable.

    Anything opened along the way is released again on failure.
    """
    tunnel = None
    client = None
    host, port = connection.host, connection.port
    try:
        if connection.ssh:
            tunnel = _start_tunnel(connection)
            host, port = tunnel.local_bind_host, tunnel.local_bind_port
        client = _create_client(connection, host, port)
        client.ping()
        return RedisSession(client=client, tunnel=tunnel)
    except BaseException as error:
        if client is not None:
            _close_client(client)
        if tunnel is not None:
            _stop_tunnel(tunnel)
        if isinstance(error, (sshtunnel.BaseSSHTunnelForwarderError, *CONNECT_ERRORS)):
            logger.warning("cannot connect to redis %s:%s: %s", host, port, error)
            return None
        raise


def apply_ttl(r, key: bytes, ttl: int) -> None:
    """Expire ``key`` after ``ttl`` seconds; -1 removes any expiry."""
    if ttl == -1:
        r.persist(key)
    else:
        r.expire(key, ttl)


def get_dbs(r):
    db_count = r.config_get("databases")["databases"]
    return int(db_count)


def get_keys(r, cursor=0, match_text="*", count=100) -> tuple[int, list[bytes]]:
    """One SCAN page. Keys stay raw bytes: decoding them would make binary keys unaddressable."""
    match_text = "*" if not match_text else match_text
    new_cursor, keys = r.scan(cursor=cursor, match=match_text, count=count)
    return new_cursor, list(keys)
