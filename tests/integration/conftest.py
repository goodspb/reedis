"""Integration tests against real TLS / Sentinel / Cluster deployments (opt in: REEDIS_INTEGRATION=1).

REEDIS_INTEGRATION=1 uv run pytest tests/integration
"""

import os

import pytest

from core.database_handler import Connection
from tests.integration import servers, ssh_server

ENABLE_ENV = "REEDIS_INTEGRATION"


def pytest_collection_modifyitems(config, items):
    here = os.path.dirname(__file__)
    reason = None
    if os.environ.get(ENABLE_ENV) != "1":
        reason = f"integration tests are opt-in: set {ENABLE_ENV}=1"
    elif not servers.binaries_available():
        reason = "redis-server / redis-cli not on PATH"
    for item in items:
        if str(item.fspath).startswith(here):
            item.add_marker(pytest.mark.integration)
            if reason:
                item.add_marker(pytest.mark.skip(reason=reason))


@pytest.fixture(autouse=True)
def _no_real_redis():
    """Overrides the unit-test guard: talking to real servers is the point here."""


@pytest.fixture(scope="session")
def tls_one_way(tmp_path_factory):
    with servers.tls_server(tmp_path_factory.mktemp("tls"), require_client_cert=False) as server:
        yield server


@pytest.fixture(scope="session")
def tls_mutual(tmp_path_factory):
    with servers.tls_server(tmp_path_factory.mktemp("mtls"), require_client_cert=True) as server:
        yield server


@pytest.fixture(scope="session")
def sentinel(tmp_path_factory):
    with servers.sentinel_setup(tmp_path_factory.mktemp("sentinel")) as setup:
        yield setup


@pytest.fixture(scope="session")
def ssh(tmp_path_factory):
    """An SSH server, and a Redis only reachable through it as far as the connection is concerned."""
    with (
        servers.plain_server(tmp_path_factory.mktemp("behind-ssh")) as target,
        ssh_server.ssh_server(tmp_path_factory.mktemp("ssh")) as gateway,
    ):
        yield gateway, target


@pytest.fixture(scope="session")
def cluster(tmp_path_factory):
    with servers.cluster_setup(tmp_path_factory.mktemp("cluster")) as setup:
        yield setup


def connection(**fields) -> Connection:
    """A saved-connection record as the connection dialog would fill it in."""
    defaults = {"name": "it", "host": "127.0.0.1", "ssl": False, "sentinel": False, "cluster": False, "ssh": False}
    return Connection(**(defaults | fields))


def ssh_connection(gateway, target, **login) -> Connection:
    return connection(
        port=target.port,
        password=target.password,
        ssh=True,
        ssh_host="127.0.0.1",
        ssh_port=str(gateway.port),
        ssh_username=gateway.username,
        **login,
    )


@pytest.fixture(params=["tls_one_way", "tls_mutual", "sentinel", "cluster", "ssh_password", "ssh_key"])
def deployment(request) -> tuple[str, Connection]:
    """Each deployment, with the Connection a user would save for it."""
    kind = request.param
    if kind.startswith("ssh_"):
        gateway, target = request.getfixturevalue("ssh")
        if kind == "ssh_password":
            return kind, ssh_connection(gateway, target, ssh_password=gateway.password)
        return kind, ssh_connection(
            gateway, target, ssh_private_key=str(gateway.key_file), ssh_passphrase=gateway.key_passphrase
        )
    setup = request.getfixturevalue(kind)
    if kind == "tls_one_way":
        conn = connection(port=setup.port, password=setup.password, ssl=True, ssl_authority=str(setup.files.ca))
    elif kind == "tls_mutual":
        conn = connection(
            port=setup.port,
            password=setup.password,
            ssl=True,
            ssl_authority=str(setup.files.ca),
            ssl_public_key=str(setup.files.client_cert),
            ssl_private_key=str(setup.files.client_key),
        )
    elif kind == "sentinel":
        conn = connection(
            port=setup.sentinel_port,
            sentinel=True,
            sentinel_master_group_name=setup.master_name,
            sentinel_redis_node_password=setup.password,
        )
    else:
        conn = connection(port=setup.ports[0], password=setup.password, cluster=True)
    return kind, conn
