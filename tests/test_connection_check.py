"""The "Test connection" button: tries what is typed in the dialog, saves nothing."""

import pytest

from core import database_handler as dbh
from core import redis_handler
from core.redis_handler import ConnectError, check_connection
from dialog import add_or_edit_connection_dialog as conn_dlg
from tests.conftest import make_connection


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(conn_dlg.QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(conn_dlg.QMessageBox, "information", lambda *a, **k: None)
    return shown


@pytest.fixture
def tests_run():
    """What the dialog asked to test: (connection, report) pairs; the test decides when to report."""
    return []


@pytest.fixture
def dialog(window, qtbot, warnings, tests_run):
    dlg = conn_dlg.AddOrEditConnectionDialog(parent=window, on_test=lambda *args: tests_run.append(args))
    qtbot.addWidget(dlg)
    return dlg


# --- core -----------------------------------------------------------------------------------


def test_check_connection_describes_the_server_and_closes_the_session(opened_sessions):
    summary = check_connection(make_connection())

    assert summary.startswith("Connected: Redis ")
    assert "16 databases" in summary
    assert [session.closed for session in opened_sessions] == [True]


def test_check_connection_says_why_it_failed(monkeypatch):
    def refuse(connection):
        raise ConnectError("Can not connect to h:1: nope")

    monkeypatch.setattr(redis_handler, "open_redis_session", refuse)
    with pytest.raises(ConnectError, match="nope"):
        check_connection(make_connection())


# --- dialog ---------------------------------------------------------------------------------


def test_the_typed_values_are_tested(dialog, tests_run):
    dialog.ui.hostEdit.setText("10.0.0.9")
    dialog.ui.portEdit.setText(" 6390 ")
    dialog.ui.passwordEdit.setText("secret")
    dialog.ui.clusterCheckBox.setChecked(True)

    dialog.ui.testButton.click()

    connection, _ = tests_run[0]
    assert (connection.host, connection.port, connection.password) == ("10.0.0.9", 6390, "secret")
    assert connection.cluster and not connection.ssh
    assert not dialog.ui.testButton.isEnabled()  # until the result is in
    assert dialog.ui.testResultLabel.text() == conn_dlg.TESTING_MESSAGE


def test_the_result_is_shown_in_the_dialog(dialog, tests_run):
    dialog.ui.testButton.click()
    tests_run[0][1]("Connected: Redis 7")

    assert dialog.ui.testResultLabel.text() == "Connected: Redis 7"
    assert dialog.ui.testButton.isEnabled()


def test_editing_after_a_test_clears_its_result(dialog, tests_run):
    dialog.ui.testButton.click()
    tests_run[0][1]("Connected: Redis 7")

    dialog.ui.hostEdit.setText("elsewhere")

    assert dialog.ui.testResultLabel.text() == ""


def test_a_result_for_older_values_is_ignored(dialog, tests_run):
    dialog.ui.testButton.click()
    dialog.ui.sslCheckBox.setChecked(True)
    assert dialog.ui.testButton.isEnabled()  # no need to wait for a test nobody wants any more
    dialog.ui.testButton.click()

    tests_run[0][1]("old")
    assert dialog.ui.testResultLabel.text() == conn_dlg.TESTING_MESSAGE

    tests_run[1][1]("new")
    assert dialog.ui.testResultLabel.text() == "new"


def test_testing_an_edited_connection_changes_nothing_saved(window, qtbot, warnings, tests_run):
    """The saved object must stay clean: any later commit would write what the user then cancelled."""
    saved = dbh.get_connections()[0]
    dialog = conn_dlg.AddOrEditConnectionDialog(
        connection_id=saved.id, parent=window, on_test=lambda *args: tests_run.append(args)
    )
    qtbot.addWidget(dialog)
    dialog.ui.hostEdit.setText("cancelled")

    dialog.ui.testButton.click()

    assert tests_run[0][0].host == "cancelled"
    assert saved.host == "127.0.0.1"
    assert not dbh.get_db_session().dirty and not dbh.get_db_session().new


@pytest.mark.parametrize("port", ["", "abc", "0", "65536", "-1", "²"])
def test_an_invalid_port_is_neither_tested_nor_saved(dialog, tests_run, warnings, port):
    before = len(dbh.get_connections())
    dialog.ui.portEdit.setText(port)

    dialog.ui.testButton.click()
    dialog.save_connection_clicked()

    assert tests_run == []
    assert len(dbh.get_connections()) == before
    assert len(warnings) == 2 and warnings[0].startswith("Port ")


def test_the_ssh_port_only_matters_with_ssh(dialog, tests_run, warnings):
    dialog.ui.sshPortEdit.setText("")
    dialog.ui.testButton.click()
    assert len(tests_run) == 1

    dialog.ui.sshCheckBox.setChecked(True)
    dialog.ui.testButton.click()
    assert len(tests_run) == 1
    assert warnings[0].startswith("SSH port ")


def test_return_still_saves(dialog):
    assert not dialog.ui.testButton.autoDefault()


# --- wired to the connection panel ----------------------------------------------------------


def _open_from_panel(window, monkeypatch, use):
    monkeypatch.setattr(conn_dlg.AddOrEditConnectionDialog, "exec", use)
    window.ui.addButton.click()
    window.ui.editButton.click()


def test_the_panel_tests_without_connecting(window, monkeypatch, opened_sessions, warnings):
    results = []

    def use(dialog):
        dialog.ui.testButton.click()
        results.append(dialog.ui.testResultLabel.text())

    _open_from_panel(window, monkeypatch, use)

    assert len(results) == 2 and all(text.startswith("Connected: Redis ") for text in results)
    assert len(opened_sessions) == 2 and all(session.closed for session in opened_sessions)
    assert window.workspace.sessions == {}


@pytest.mark.parametrize(
    ("error", "shown"),
    [(ConnectError("Can not connect: why"), "Can not connect: why"), (OSError("x"), "Redis error: x")],
)
def test_the_panel_shows_why_a_test_failed(window, monkeypatch, warnings, error, shown):
    def fail(connection):
        raise error

    monkeypatch.setattr(redis_handler, "open_redis_session", fail)
    results = []

    def use(dialog):
        dialog.ui.testButton.click()
        results.append(dialog.ui.testResultLabel.text())

    _open_from_panel(window, monkeypatch, use)

    assert results == [shown, shown]
    assert warnings == []  # in the dialog, not in a box on top of it
