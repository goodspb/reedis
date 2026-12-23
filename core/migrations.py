"""Versioned schema migrations for the local SQLite settings database.

The applied version is stored in SQLite's built-in ``PRAGMA user_version``.
Databases created before migrations existed report version 0, so every
migration must be idempotent against the schemas those builds could leave.

To change the schema: append a function to ``MIGRATIONS``. Never edit or
reorder existing entries.
"""

from collections.abc import Callable

from sqlalchemy import Connection as SAConnection
from sqlalchemy import Engine, inspect, text

Migration = Callable[[SAConnection], None]


def _column_names(conn: SAConnection, table: str) -> set[str]:
    return {column["name"] for column in inspect(conn).get_columns(table)}


def _v1_create_connections(conn: SAConnection) -> None:
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS connections (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                host VARCHAR(255),
                port INTEGER,
                username VARCHAR(255),
                password VARCHAR(255),
                ssh BOOLEAN,
                ssl BOOLEAN,
                sentinel BOOLEAN,
                cluster BOOLEAN,
                readonly BOOLEAN,
                ssh_host VARCHAR(255),
                ssh_port VARCHAR(255),
                ssh_username VARCHAR(255),
                ssh_password VARCHAR(255),
                ssh_private_key VARCHAR(255),
                ssh_passphrase VARCHAR(255),
                ssh_timeout INTEGER,
                ssl_public_key VARCHAR(255),
                ssl_private_key VARCHAR(255),
                ssl_authority VARCHAR(255),
                sentinel_master_group_name VARCHAR(255),
                sentinel_redis_node_password VARCHAR(255)
            )
            """
        )
    )
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_connections_id ON connections (id)"))


def _v2_add_connection_name(conn: SAConnection) -> None:
    if "name" not in _column_names(conn, "connections"):
        conn.execute(text("ALTER TABLE connections ADD COLUMN name VARCHAR(255) DEFAULT ''"))


MIGRATIONS: tuple[Migration, ...] = (
    _v1_create_connections,
    _v2_add_connection_name,
)

LATEST_VERSION = len(MIGRATIONS)


def get_schema_version(conn: SAConnection) -> int:
    return int(conn.execute(text("PRAGMA user_version")).scalar_one())


def migrate(engine: Engine) -> int:
    """Apply pending migrations in order, each in its own transaction. Returns the final version."""
    with engine.connect() as conn:
        current = get_schema_version(conn)
    if current > LATEST_VERSION:
        raise RuntimeError(
            f"Settings database schema v{current} is newer than this Reedis build supports (v{LATEST_VERSION})."
        )
    for version, migration in enumerate(MIGRATIONS[current:], start=current + 1):
        with engine.begin() as conn:
            migration(conn)
            # PRAGMA does not accept bound parameters; version is an int we control.
            conn.execute(text(f"PRAGMA user_version = {version}"))
    return LATEST_VERSION
