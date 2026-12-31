import logging
import socket
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

import paramiko
import redis
import sshtunnel
from redis.cluster import RedisCluster
from redis.exceptions import RedisClusterException
from redis.sentinel import Sentinel

from core.database_handler import Connection
from core.read_only import ReadOnlyRedis, ReadOnlyRedisCluster

logger = logging.getLogger(__name__)

# Failures that mean "could not connect" (reported to the user) rather than a bug.
CONNECT_ERRORS = (redis.RedisError, RedisClusterException, OSError)
SSH_ERRORS = (sshtunnel.BaseSSHTunnelForwarderError, paramiko.SSHException)


class ConnectError(Exception):
    """Redis could not be reached or refused us; the message says where and why, for the user."""


# Without timeouts a dead network blocks a worker thread (and app exit) forever.
CONNECT_TIMEOUT_SECONDS = 10
COMMAND_TIMEOUT_SECONDS = 30
DEFAULT_DB_COUNT = 16
# Used when a saved connection has no usable SSH timeout (older rows, or 0).
DEFAULT_SSH_TIMEOUT_SECONDS = 30
# Only this machine may use the tunnel: on 0.0.0.0 (sshtunnel's default) anyone on the network could reach Redis.
TUNNEL_LOCAL_BIND_ADDRESS = ("127.0.0.1", 0)

ClientFactory = Callable[[int], redis.Redis]


@dataclass
class RedisSession:
    """An open Redis connection (db 0 client, per-db clients, SSH tunnel), released together by close().

    Use ``client_for_db(n)`` rather than SELECT: SELECT only switches the one pooled connection that
    runs it, so with several connections (and threads) later commands may hit another database.
    """

    client: redis.Redis
    tunnel: sshtunnel.SSHTunnelForwarder | None = None
    client_factory: ClientFactory | None = None  # builds a client bound to a given db
    read_only: bool = False  # the clients refuse writes (core/read_only.py)
    _db_clients: dict[int, redis.Redis] = field(default_factory=dict, init=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _closed: bool = field(default=False, init=False, repr=False)

    @property
    def closed(self) -> bool:
        return self._closed

    def client_for_db(self, db: int) -> redis.Redis:
        if db == 0:
            return self.client
        if self.client_factory is None:
            raise ValueError(f"this connection only serves db 0, not db {db}")
        with self._lock:
            if db not in self._db_clients:
                self._db_clients[db] = self.client_factory(db)
            return self._db_clients[db]

    def close(self) -> None:
        """Release every client's connections, then the tunnel. Safe to call more than once."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            clients = [self.client, *self._db_clients.values()]
            self._db_clients.clear()
        for client in clients:
            _close_client(client)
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


def _load_private_key(connection: Connection) -> paramiko.PKey | None:
    """Read the configured key ourselves: sshtunnel only logs an unreadable key and moves on."""
    path = connection.ssh_private_key
    if not path:
        return None
    passphrase = connection.ssh_passphrase.encode() if connection.ssh_passphrase else None
    try:
        return paramiko.PKey.from_path(path, password=passphrase)
    # TypeError: the key is encrypted but no passphrase was given (raised by cryptography).
    except (OSError, ValueError, TypeError, paramiko.SSHException) as error:
        raise paramiko.SSHException(f"Can not read SSH private key {path}: {error}") from error


def _ssh_timeout(connection: Connection) -> int:
    timeout = connection.ssh_timeout
    return timeout if timeout and timeout > 0 else DEFAULT_SSH_TIMEOUT_SECONDS


def _probe_ssh_host(connection: Connection) -> None:
    """Fail within the connection's SSH timeout if the SSH host does not answer.

    sshtunnel has no connect timeout: paramiko would wait for the OS one (minutes) on a firewalled host.
    Login and handshake are bounded by paramiko's own banner and auth timeouts.
    """
    address = (connection.ssh_host, int(connection.ssh_port))
    timeout = _ssh_timeout(connection)
    where = f"SSH host {address[0]}:{address[1]}"
    try:
        socket.create_connection(address, timeout=timeout).close()
    except TimeoutError as error:
        raise sshtunnel.BaseSSHTunnelForwarderError(f"{where} did not answer within {timeout} s") from error
    except OSError as error:
        raise sshtunnel.BaseSSHTunnelForwarderError(f"Can not reach {where}: {error}") from error


def _start_tunnel(connection: Connection) -> sshtunnel.SSHTunnelForwarder:
    ssh_pkey = _load_private_key(connection)
    _probe_ssh_host(connection)
    try:
        tunnel = sshtunnel.SSHTunnelForwarder(
            (connection.ssh_host, int(connection.ssh_port)),
            ssh_username=connection.ssh_username,
            ssh_password=connection.ssh_password,
            ssh_pkey=ssh_pkey,
            remote_bind_address=(connection.host, int(connection.port)),
            local_bind_address=TUNNEL_LOCAL_BIND_ADDRESS,
        )
    except ValueError as error:  # sshtunnel's way of saying "no password and no usable key"
        raise sshtunnel.BaseSSHTunnelForwarderError(str(error)) from error
    # Non-daemon threads would keep the process alive if the tunnel is ever left running.
    tunnel.daemon_forward_servers = True
    tunnel.daemon_transport = True
    tunnel.start()
    return tunnel


def _create_client(connection: Connection, host: str, port: int) -> tuple[redis.Redis, ClientFactory | None]:
    """The db 0 client and a factory for clients bound to other dbs (None: cluster has only db 0)."""
    redis_class = ReadOnlyRedis if connection.readonly else redis.Redis
    timeouts = {"socket_connect_timeout": CONNECT_TIMEOUT_SECONDS, "socket_timeout": COMMAND_TIMEOUT_SECONDS}
    if connection.sentinel:
        sentinel = Sentinel([(host, port)], sentinel_kwargs=timeouts)

        def master(db: int) -> redis.Redis:
            return sentinel.master_for(
                connection.sentinel_master_group_name,
                redis_class=redis_class,
                password=connection.sentinel_redis_node_password,
                db=db,
                **timeouts,
            )

        return master(0), master
    options = {
        "host": host,
        "port": port,
        "username": connection.username or None,  # None: Redis' "default" user
        "password": connection.password or None,
        **timeouts,
    }
    if connection.ssl:
        options |= {
            "ssl": True,
            "ssl_keyfile": connection.ssl_private_key or None,
            "ssl_certfile": connection.ssl_public_key or None,
            # The dialog picks a CA *file*: ssl_ca_certs. (ssl_ca_path expects a directory of hashed certs.)
            "ssl_ca_certs": connection.ssl_authority or None,
        }
    if connection.cluster:
        cluster_class = ReadOnlyRedisCluster if connection.readonly else RedisCluster
        return cluster_class(**options), None  # no db argument: cluster mode only has db 0 and rejects it
    return redis_class(db=0, **options), lambda db: redis_class(db=db, **options)


def open_redis_session(connection: Connection) -> RedisSession:
    """Connect (through an SSH tunnel if configured) and ping.

    Raises ConnectError, saying why, if Redis is unreachable or refuses us (bad password, TLS
    certificate, SSH...). Anything opened along the way is released again on failure.
    """
    tunnel = None
    client = None
    host, port = connection.host, connection.port
    try:
        if connection.ssh:
            tunnel = _start_tunnel(connection)
            host, port = tunnel.local_bind_host, tunnel.local_bind_port
        client, factory = _create_client(connection, host, port)
        client.ping()
        return RedisSession(client=client, tunnel=tunnel, client_factory=factory, read_only=bool(connection.readonly))
    except BaseException as error:
        if client is not None:
            _close_client(client)
        if tunnel is not None:
            _stop_tunnel(tunnel)
        if isinstance(error, (*SSH_ERRORS, *CONNECT_ERRORS)):
            logger.warning("cannot connect to redis %s:%s: %s", host, port, error)
            raise ConnectError(f"Can not connect to {connection.host}:{connection.port}: {error}") from error
        raise


@dataclass(frozen=True)
class ConnectedServer:
    session: RedisSession
    info: dict
    db_count: int


def connect_and_describe(connection: Connection) -> ConnectedServer:
    """Open a session and fetch what the connection panel shows. Raises ConnectError if unreachable."""
    session = open_redis_session(connection)
    try:
        return ConnectedServer(session, session.client.info(), get_dbs(session.client))
    except BaseException:
        session.close()
        raise


def check_connection(connection: Connection) -> str:
    """Connect the way the app would, then hang up. Returns a summary for the user; raises like connecting does."""
    server = connect_and_describe(connection)
    server.session.close()
    databases = "1 database" if server.db_count == 1 else f"{server.db_count} databases"
    return f"Connected: Redis {server.info.get('redis_version', '(unknown version)')}, {databases}"


def apply_ttl(r, key: bytes, ttl: int) -> None:
    """Expire ``key`` after ``ttl`` seconds; -1 removes any expiry."""
    if ttl == -1:
        r.persist(key)
    else:
        r.expire(key, ttl)


def get_dbs(r) -> int:
    """Number of logical databases. Falls back to INFO when CONFIG is disabled (common on managed Redis)."""
    if isinstance(r, RedisCluster):
        return 1  # cluster mode only has db 0
    try:
        return int(r.config_get("databases")["databases"])
    except redis.ResponseError, KeyError, ValueError:
        logger.info("CONFIG GET databases unavailable; estimating database count from INFO")
    used = [int(name[2:]) for name in r.info("keyspace") if name.startswith("db") and name[2:].isdigit()]
    return max([DEFAULT_DB_COUNT, *(n + 1 for n in used)])


def get_key_counts(r) -> dict[int, int]:
    """Number of keys per logical database; empty ones are left out."""
    if isinstance(r, RedisCluster):  # each primary counts only its own keys
        nodes = r.info("keyspace", target_nodes=RedisCluster.PRIMARIES).values()
        return {0: sum(node.get("db0", {}).get("keys", 0) for node in nodes)}
    return {
        int(name[2:]): stats["keys"]
        for name, stats in r.info("keyspace").items()
        if name.startswith("db") and name[2:].isdigit()
    }


# Where a key listing continues: SCAN's integer cursor, or for a cluster the (node, cursor) pairs of
# nodes not finished yet. 0 means start (as input) / every key listed (as output).
KeyCursor = int | tuple[tuple[str, int], ...]


def get_keys(r, cursor: KeyCursor = 0, match_text: str | bytes = "*", count=100) -> tuple[KeyCursor, list[bytes]]:
    """One SCAN page. Keys stay raw bytes: decoding them would make binary keys unaddressable."""
    match_text = "*" if not match_text else match_text
    if isinstance(r, RedisCluster):
        return _get_cluster_keys(r, cursor, match_text, count)
    new_cursor, keys = r.scan(cursor=cursor, match=match_text, count=count)
    return new_cursor, list(keys)


def _get_cluster_keys(r: RedisCluster, cursor: KeyCursor, match_text: str, count: int):
    """Each primary holds its own keys and SCAN cursor: start on all of them, then continue node by node."""
    if cursor == 0:
        cursors, keys = r.scan(cursor=0, match=match_text, count=count)
    else:
        cursors, keys = {}, []
        for name, node_cursor in cursor:
            node = r.get_node(node_name=name)
            node_cursors, page = r.scan(cursor=node_cursor, match=match_text, count=count, target_nodes=node)
            cursors |= node_cursors
            keys += page
    remaining = tuple(sorted((name, c) for name, c in cursors.items() if c != 0))
    return remaining or 0, list(keys)
