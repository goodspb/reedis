import os
import tempfile

# Must run before any project module is imported: keep tests off the user's ~/.reedis
# and let Qt run without a display (CI, SSH sessions).
os.environ["REEDIS_HOME"] = tempfile.mkdtemp(prefix="reedis-test-home-")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import fakeredis  # noqa: E402
import pytest  # noqa: E402

from core import database_handler  # noqa: E402
from core.redis_handler import RedisSession  # noqa: E402
from window import main_window as mw  # noqa: E402

FAKE_DB_COUNT = 16


class FakeRedis(fakeredis.FakeRedis):
    """fakeredis lacks CONFIG GET (as do many managed Redis services); Reedis needs `databases`."""

    def config_get(self, pattern="*", *args, **kwargs):
        if pattern == "databases":
            return {"databases": str(FAKE_DB_COUNT)}
        return super().config_get(pattern, *args, **kwargs)


@pytest.fixture
def db(tmp_path):
    session = database_handler.init_db(f"sqlite:///{tmp_path / 'reedis.db'}")
    yield session
    database_handler.close_db()


@pytest.fixture
def fake_redis():
    server = fakeredis.FakeServer()
    return FakeRedis(server=server)


def make_connection(**overrides) -> database_handler.Connection:
    fields = {"host": "127.0.0.1", "port": 6379, "name": "local"} | overrides
    return database_handler.Connection(**fields)


@pytest.fixture
def opened_sessions(fake_redis, monkeypatch) -> list[RedisSession]:
    """Every RedisSession the window opens (all share one fake server)."""
    sessions: list[RedisSession] = []

    def fake_open(connection):
        session = RedisSession(client=fake_redis)
        sessions.append(session)
        return session

    monkeypatch.setattr(mw, "open_redis_session", fake_open)
    return sessions


@pytest.fixture
def window(qtbot, db, opened_sessions):
    database_handler.add_or_edit_connections(make_connection(name="local"), create=True)
    w = mw.MainWindow()
    qtbot.addWidget(w)
    return w


@pytest.fixture
def connected(window):
    window.connect_button_clicked(False)
    return window


def table_rows(w) -> list[list]:
    model = w.ui.contentTable.model()
    return [[model.data(model.index(r, c)) for c in range(model.columnCount())] for r in range(model.rowCount())]


def key_list(w) -> list[str]:
    model = w.ui.keyList.model()
    return [model.data(model.index(r, 0)) for r in range(model.rowCount())]


def open_key(w, key: str):
    model = w.ui.keyList.model()
    row = key_list(w).index(key)
    w.key_click(model.index(row, 0))
