"""The main window, used as a user would, against each real deployment."""

import uuid

import pytest
from PySide6.QtWidgets import QMessageBox

from common.constant import DISCONNECT_BTN
from core import database_handler as dbh
from core.redis_handler import open_redis_session
from tests.conftest import key_list, open_key, table_rows
from window import main_window as mw
from window.task_runner import TaskRunner

KEY_COUNT = 150  # more than one page of the key list


@pytest.fixture
def seeded(deployment):
    """The deployment with KEY_COUNT string keys and a hash under a prefix of this test's own."""
    kind, conn = deployment
    session = open_redis_session(conn)
    prefix = f"w:{uuid.uuid4().hex[:8]}:"
    for i in range(KEY_COUNT):
        session.client.set(f"{prefix}{i:03d}", i)
    session.client.hset(f"{prefix}hash", mapping={"field": "value"})
    yield kind, conn, prefix
    for key in list(session.client.scan_iter(match=f"{prefix}*")):
        session.client.delete(key)
    session.close()


@pytest.fixture
def window(qtbot, db, seeded, monkeypatch):
    kind, conn, prefix = seeded
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    dbh.add_or_edit_connections(conn, create=True)
    w = mw.MainWindow(tasks=TaskRunner(inline=True))
    qtbot.addWidget(w)
    w.ui.searchInput.setText(prefix)  # only this test's keys
    yield kind, w, prefix, warnings
    w.close()


def test_browse_and_edit_through_the_window(window):
    kind, w, prefix, warnings = window

    w.ui.connectButton.click()
    assert w.ui.connectButton.text() == DISCONNECT_BTN, warnings
    assert w.ui.dbList.count() == (1 if kind == "cluster" else 16)

    while w.ui.loadMoreKeyButton.isEnabled():
        w.ui.loadMoreKeyButton.click()
    assert len(set(key_list(w))) == KEY_COUNT + 1

    open_key(w, f"{prefix}hash")
    assert table_rows(w) == [["field", "value"]]

    open_key(w, f"{prefix}007")
    w.ui.contentStrEdit.setPlainText("seven")
    w.ui.saveContentButton.click()
    w.content.refresh()
    assert w.ui.contentStrEdit.toPlainText() == "seven"
    assert warnings == []
