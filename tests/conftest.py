import os
import tempfile

# Must run before any project module is imported: keep tests off the user's ~/.reedis
# and let Qt run without a display (CI, SSH sessions).
os.environ["REEDIS_HOME"] = tempfile.mkdtemp(prefix="reedis-test-home-")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import fakeredis  # noqa: E402
import pytest  # noqa: E402
import redis.connection  # noqa: E402
from PySide6.QtCore import QModelIndex  # noqa: E402

from common.raw_item import RAW_ROLE  # noqa: E402
from core import database_handler, redis_handler  # noqa: E402
from core.read_only import ReadOnlyMixin  # noqa: E402
from core.redis_handler import RedisSession  # noqa: E402
from window import main_window as mw  # noqa: E402
from window.task_runner import TaskRunner  # noqa: E402

FAKE_DB_COUNT = 16


@pytest.fixture(autouse=True)
def _no_real_redis(monkeypatch):
    """Safety net: tests must never open a socket to a real Redis (a developer's local one included).

    fakeredis connections override ``_connect``, so only real TCP/SSL/unix connections hit this.
    """

    def refuse(self, *args, **kwargs):
        raise RuntimeError(f"test tried to connect to a real Redis at {getattr(self, 'host', '?')}")

    for cls in (
        redis.connection.Connection,
        redis.connection.SSLConnection,
        redis.connection.UnixDomainSocketConnection,
    ):
        monkeypatch.setattr(cls, "_connect", refuse)


class FakeRedis(fakeredis.FakeRedis):
    """fakeredis lacks CONFIG GET (as do many managed Redis services); Reedis needs `databases`."""

    def config_get(self, pattern="*", *args, **kwargs):
        if pattern == "databases":
            return {"databases": str(FAKE_DB_COUNT)}
        return super().config_get(pattern, *args, **kwargs)


class ReadOnlyFakeRedis(ReadOnlyMixin, FakeRedis):
    """What a read-only connection gets in place of FakeRedis."""


@pytest.fixture
def db(tmp_path):
    session = database_handler.init_db(f"sqlite:///{tmp_path / 'reedis.db'}")
    yield session
    database_handler.close_db()


@pytest.fixture
def fake_server():
    return fakeredis.FakeServer()


@pytest.fixture
def fake_redis(fake_server):
    return FakeRedis(server=fake_server)


def make_connection(**overrides) -> database_handler.Connection:
    fields = {"host": "127.0.0.1", "port": 6379, "name": "local"} | overrides
    return database_handler.Connection(**fields)


@pytest.fixture
def opened_sessions(fake_redis, fake_server, monkeypatch) -> list[RedisSession]:
    """Every RedisSession the window opens (all share one fake server)."""
    sessions: list[RedisSession] = []

    def fake_open(connection):
        if connection.readonly:
            session = RedisSession(
                client=ReadOnlyFakeRedis(server=fake_server),
                client_factory=lambda db: ReadOnlyFakeRedis(server=fake_server, db=db),
                read_only=True,
            )
        else:
            session = RedisSession(client=fake_redis, client_factory=lambda db: FakeRedis(server=fake_server, db=db))
        sessions.append(session)
        return session

    monkeypatch.setattr(redis_handler, "open_redis_session", fake_open)
    return sessions


@pytest.fixture
def window(qtbot, db, opened_sessions):
    """MainWindow whose background tasks run inline, so tests can assert right after an action."""
    database_handler.add_or_edit_connections(make_connection(name="local"), create=True)
    w = mw.MainWindow(tasks=TaskRunner(inline=True))
    qtbot.addWidget(w)
    return w


@pytest.fixture
def connected(window):
    window.connections.toggle()
    return window


def table_rows(w) -> list[list]:
    model = w.ui.contentTable.model()
    return [[model.data(model.index(r, c)) for c in range(model.columnCount())] for r in range(model.rowCount())]


def key_indexes(w) -> list:
    """The model indexes of every listed key, top to bottom, whatever folder they are in."""
    model = w.ui.keyList.model()

    def walk(parent):
        for row in range(model.rowCount(parent)):
            index = model.index(row, 0, parent)
            if index.data(RAW_ROLE) is not None:
                yield index
            yield from walk(index)

    return list(walk(QModelIndex()))


def key_list(w) -> list[str]:
    return [index.data() for index in key_indexes(w)]


def key_index(w, key: str):
    return key_indexes(w)[key_list(w).index(key)]


def open_key(w, key: str):
    w.keys.key_clicked(key_index(w, key))
