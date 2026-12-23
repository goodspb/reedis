import logging
import os

from sqlalchemy import Boolean, Column, Engine, Integer, String, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from core.migrations import migrate
from util.setting_util import get_user_setting_dir

logger = logging.getLogger(__name__)

DB_FILE_NAME = "reedis.db"
SQL_ECHO_ENV = "REEDIS_SQL_ECHO"

Base = declarative_base()


class Connection(Base):
    __tablename__ = "connections"
    id = Column(Integer, primary_key=True, autoincrement="auto", index=True)
    host = Column(String(255))
    port = Column(Integer, default=6379)
    username = Column(String(255), default="")
    password = Column(String(255), default="")
    ssh = Column(Boolean, default=False)
    ssl = Column(Boolean, default=False)
    sentinel = Column(Boolean, default=False)
    cluster = Column(Boolean, default=False)
    readonly = Column(Boolean, default=False)
    ssh_host = Column(String(255), default="")
    ssh_port = Column(String(255), default="")
    ssh_username = Column(String(255), default="")
    ssh_password = Column(String(255), default="")
    ssh_private_key = Column(String(255), default="")
    ssh_passphrase = Column(String(255), default="")
    ssh_timeout = Column(Integer, default=30)
    ssl_public_key = Column(String(255), default="")
    ssl_private_key = Column(String(255), default="")
    ssl_authority = Column(String(255), default="")
    sentinel_master_group_name = Column(String(255), default="")
    sentinel_redis_node_password = Column(String(255), default="")
    name = Column(String(255), default="")


_engine: Engine | None = None
_session: Session | None = None


def default_db_url() -> str:
    return f"sqlite:///{get_user_setting_dir()}{DB_FILE_NAME}"


def init_db(db_url: str | None = None) -> Session:
    """(Re)initialise the settings database: create the engine, run migrations, open the session."""
    global _engine, _session
    close_db()
    url = db_url or default_db_url()
    # Off by default: SQL echo would print stored passwords to the console.
    echo = os.environ.get(SQL_ECHO_ENV) == "1"
    _engine = create_engine(url, echo=echo, connect_args={"check_same_thread": False})
    version = migrate(_engine)
    logger.info("settings database ready at %s (schema v%d)", url, version)
    _session = sessionmaker(bind=_engine, autoflush=False, autocommit=False)()
    return _session


def close_db() -> None:
    global _engine, _session
    if _session is not None:
        _session.close()
        _session = None
    if _engine is not None:
        _engine.dispose()
        _engine = None


def get_db_session() -> Session:
    return _session if _session is not None else init_db()


def get_connections() -> list[Connection]:
    return get_db_session().query(Connection).all()


def get_connection(cid) -> Connection | None:
    if not cid:
        return None
    return get_db_session().query(Connection).filter_by(id=cid).first()


def add_or_edit_connections(connection: Connection, create=False) -> tuple[bool, str]:
    s = get_db_session()
    if create:
        s.add(connection)
    s.commit()
    return True, ""


def delete_connection(cid) -> bool:
    s = get_db_session()
    connection = get_connection(cid)
    if not connection:
        return False
    s.delete(connection)
    s.commit()
    return True
