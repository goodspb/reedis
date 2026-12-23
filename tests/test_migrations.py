import pytest
from sqlalchemy import create_engine, inspect, text

from core.migrations import LATEST_VERSION, get_schema_version, migrate

# Schema written by Reedis <= 0.2.0 (SQLAlchemy create_all, before the `name` column existed).
LEGACY_V0_SCHEMA = """
CREATE TABLE connections (
    id INTEGER NOT NULL PRIMARY KEY, host VARCHAR(255), port INTEGER,
    username VARCHAR(255), password VARCHAR(255), ssh BOOLEAN, ssl BOOLEAN,
    sentinel BOOLEAN, cluster BOOLEAN, readonly BOOLEAN, ssh_host VARCHAR(255),
    ssh_port VARCHAR(255), ssh_username VARCHAR(255), ssh_password VARCHAR(255),
    ssh_private_key VARCHAR(255), ssh_passphrase VARCHAR(255), ssh_timeout INTEGER,
    ssl_public_key VARCHAR(255), ssl_private_key VARCHAR(255), ssl_authority VARCHAR(255),
    sentinel_master_group_name VARCHAR(255), sentinel_redis_node_password VARCHAR(255)
)
"""


@pytest.fixture
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    yield eng
    eng.dispose()


def _columns(engine) -> set[str]:
    return {c["name"] for c in inspect(engine).get_columns("connections")}


def _version(engine) -> int:
    with engine.connect() as conn:
        return get_schema_version(conn)


def test_fresh_database_gets_full_schema(engine):
    assert migrate(engine) == LATEST_VERSION
    assert _version(engine) == LATEST_VERSION
    assert {"host", "port", "password", "ssh_private_key", "name"} <= _columns(engine)


def test_legacy_database_without_name_keeps_rows(engine):
    with engine.begin() as conn:
        conn.execute(text(LEGACY_V0_SCHEMA))
        conn.execute(text("INSERT INTO connections (host, port) VALUES ('db.example', 6380)"))

    migrate(engine)

    assert "name" in _columns(engine)
    with engine.connect() as conn:
        row = conn.execute(text("SELECT host, port, name FROM connections")).one()
    assert tuple(row) == ("db.example", 6380, "")


def test_legacy_database_that_already_has_name(engine):
    with engine.begin() as conn:
        conn.execute(text(LEGACY_V0_SCHEMA))
        conn.execute(text("ALTER TABLE connections ADD COLUMN name VARCHAR(255) DEFAULT ''"))

    migrate(engine)

    assert _version(engine) == LATEST_VERSION


def test_migrate_is_idempotent(engine):
    migrate(engine)
    migrate(engine)
    assert _version(engine) == LATEST_VERSION


def test_refuses_database_from_newer_build(engine):
    with engine.begin() as conn:
        conn.execute(text(f"PRAGMA user_version = {LATEST_VERSION + 1}"))

    with pytest.raises(RuntimeError, match="newer"):
        migrate(engine)
