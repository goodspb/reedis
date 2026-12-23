from core import database_handler as dbh
from tests.conftest import make_connection


def test_add_and_list_connections(db):
    ok, err = dbh.add_or_edit_connections(make_connection(name="a"), create=True)

    assert (ok, err) == (True, "")
    assert [c.name for c in dbh.get_connections()] == ["a"]


def test_defaults_are_applied(db):
    conn = make_connection()
    dbh.add_or_edit_connections(conn, create=True)

    stored = dbh.get_connection(conn.id)
    assert stored.ssh is False
    assert stored.ssh_timeout == 30
    assert stored.password == ""


def test_edit_connection(db):
    conn = make_connection(name="before")
    dbh.add_or_edit_connections(conn, create=True)

    conn.name = "after"
    dbh.add_or_edit_connections(conn)

    assert dbh.get_connection(conn.id).name == "after"


def test_get_connection_with_empty_id_returns_none(db):
    assert dbh.get_connection(None) is None
    assert dbh.get_connection(0) is None


def test_delete_connection(db):
    conn = make_connection()
    dbh.add_or_edit_connections(conn, create=True)

    assert dbh.delete_connection(conn.id) is True
    assert dbh.get_connections() == []


def test_delete_missing_connection_returns_false(db):
    assert dbh.delete_connection(12345) is False


def test_data_persists_across_reinit(tmp_path):
    url = f"sqlite:///{tmp_path / 'persist.db'}"
    dbh.init_db(url)
    dbh.add_or_edit_connections(make_connection(name="kept"), create=True)

    dbh.init_db(url)
    try:
        assert [c.name for c in dbh.get_connections()] == ["kept"]
    finally:
        dbh.close_db()


def test_get_db_session_initialises_lazily(monkeypatch, tmp_path):
    dbh.close_db()
    monkeypatch.setenv("REEDIS_HOME", str(tmp_path))
    try:
        assert dbh.get_connections() == []
        assert (tmp_path / dbh.DB_FILE_NAME).exists()
    finally:
        dbh.close_db()
