"""Saved connections, connect/disconnect, server INFO and the db list."""

import json
import logging
from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import QHeaderView, QMainWindow, QMessageBox

from common.constant import CONNECT_BTN, CONNECTED_LABEL, DISCONNECT_BTN
from core.database_handler import Connection, delete_connection, get_connection, get_connections
from core.redis_handler import ConnectedServer, check_connection, connect_and_describe, get_key_counts
from dialog.add_or_edit_connection_dialog import AddOrEditConnectionDialog
from ui.ui_main import Ui_MainWindow
from window import feedback
from window.workspace import CHANNEL_CONNECT, CHANNEL_COUNTS, STACK_INFO, Workspace

logger = logging.getLogger(__name__)

CONNECT_FAILED = "Can not connect to redis."


class ConnectionPanel(QObject):
    # workspace.connection_id / workspace.db changed: reload the key list, close the open key.
    db_changed = Signal()
    # No server is shown any more: keys and content must be cleared.
    cleared = Signal()

    def __init__(self, window: QMainWindow, ui: Ui_MainWindow, workspace: Workspace):
        super().__init__(window)
        self._window = window
        self._ui = ui
        self._ws = workspace

        ui.actionAdd.triggered.connect(self.add_connection)
        ui.addButton.clicked.connect(self.add_connection)
        ui.editButton.clicked.connect(self.edit_connection)
        ui.cloneButton.clicked.connect(self.clone_connection)
        ui.deleteButton.clicked.connect(self.delete_connection)
        ui.connectButton.clicked.connect(self.toggle)
        ui.connectionList.activated.connect(self.connection_changed)
        ui.dbList.activated.connect(self.select_db)

        ui.infoTable.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        ui.infoTable.setModel(QStandardItemModel())
        ui.infoSearchLineEdit.textChanged.connect(self.info_search_changed)

        for connection in get_connections() or []:
            label = connection.name if connection.name else f"{connection.host}:{connection.port}"
            ui.connectionList.addItem(label, connection.id)

    # --- connect / disconnect --------------------------------------------------------------

    def toggle(self) -> None:
        """Connect to the selected connection, or disconnect from it."""
        index = self._ui.connectionList.currentIndex()
        connection_id = self._ui.connectionList.itemData(index)
        text = self._ui.connectionList.itemText(index)

        if self._ui.connectButton.text() == DISCONNECT_BTN:
            self._ws.connection_id = None
            self._ws.close_session(connection_id)
            self._clear()
            return

        connection = get_connection(connection_id)
        if not connection:
            feedback.warn(self._window, CONNECT_FAILED)
            return

        self._ui.connectButton.setEnabled(False)  # no second connect while this one is in flight
        feedback.set_status(self._window, f"Connecting to {text}…")
        self._ws.tasks.run(
            partial(connect_and_describe, connection),
            on_success=partial(self._on_connected, connection_id, index, text),
            on_error=self._on_connect_failed,
            on_discard=_close_discarded_server,
            channel=CHANNEL_CONNECT,
        )

    def _on_connected(self, connection_id: int, index: int, text: str, server: ConnectedServer) -> None:
        self._ui.connectButton.setEnabled(True)
        feedback.set_status(self._window)
        self._ws.add_server(connection_id, server)
        self._ui.connectionList.setItemText(index, text + CONNECTED_LABEL)
        if self._ui.connectionList.currentIndex() == index:  # user may have switched meanwhile
            self._ws.connection_id = connection_id
            self._show_server()

    def _on_connect_failed(self, error: BaseException) -> None:
        self._ui.connectButton.setEnabled(True)
        feedback.show_task_error(self._window, error)

    def connection_changed(self, index: int) -> None:
        connection_id = self._ui.connectionList.itemData(index)
        if connection_id is not None and connection_id == self._ws.connection_id:
            return  # picked again: keep the open key and its unsaved edits
        if connection_id not in self._ws.sessions:
            self._ws.connection_id = None  # else writes would still reach the previous server
            self._clear()
            return
        self._ws.connection_id = connection_id
        self._show_server()

    def _show_server(self) -> None:
        server = self._ws.current_server()
        self._ui.connectButton.setText(DISCONNECT_BTN)
        self._ui.deleteButton.setDisabled(True)
        self._ui.editButton.setDisabled(True)
        self._show_info(server.info)

        self._ui.dbList.clear()
        for db in range(server.db_count):
            self._ui.dbList.addItem(_db_label(db, server.info.get(f"db{db}", {}).get("keys", 0)), db)
        self._ws.db = 0
        self.db_changed.emit()

    def _clear(self) -> None:
        self._ws.tasks.cancel(CHANNEL_COUNTS)
        self._ui.deleteButton.setDisabled(False)
        self._ui.editButton.setDisabled(False)
        self._ui.connectButton.setText(CONNECT_BTN)
        connections = self._ui.connectionList
        connections.setItemText(connections.currentIndex(), connections.currentText().replace(CONNECTED_LABEL, ""))
        self._ui.dbList.clear()
        info = self._ui.infoTable.model()
        info.removeRows(0, info.rowCount())
        self.cleared.emit()

    def select_db(self, index: int) -> None:
        server = self._ws.current_server()
        if server is None or not 0 <= index < server.db_count:
            return
        self._ws.db = index
        self.db_changed.emit()

    def refresh_key_counts(self) -> None:
        """Read again, in the background, how many keys each db has."""
        r = self._ws.current_redis()
        if r:
            self._ws.tasks.run(
                partial(get_key_counts, r),
                on_success=self._show_key_counts,
                # Only a hint: what the user asked for reports its own errors.
                on_error=lambda error: logger.warning("could not count the keys: %s", error),
                channel=CHANNEL_COUNTS,
            )

    def _show_key_counts(self, counts: dict[int, int]) -> None:
        for index in range(self._ui.dbList.count()):
            db = self._ui.dbList.itemData(index)
            self._ui.dbList.setItemText(index, _db_label(db, counts.get(db, 0)))

    # --- server INFO -----------------------------------------------------------------------

    def info_search_changed(self) -> None:
        server = self._ws.current_server()
        if server is not None:
            self._show_info(server.info)

    def _show_info(self, info: dict) -> None:
        self._ui.stackedContents.setCurrentIndex(STACK_INFO)
        model = self._ui.infoTable.model()
        model.removeRows(0, model.rowCount())
        model.removeColumns(0, model.columnCount())
        model.setHorizontalHeaderLabels(["Key", "Value"])
        search = self._ui.infoSearchLineEdit.text()
        for name, value in info.items():
            if search and search not in name:
                continue
            row = model.rowCount()
            model.insertRow(row)
            model.setData(model.index(row, 0), name)
            model.setData(model.index(row, 1), json.dumps(value) if isinstance(value, dict) else value)

    # --- saved connections -----------------------------------------------------------------

    def add_connection(self) -> None:
        self._open_dialog(connection_id=None, index=0)

    def edit_connection(self) -> None:
        index = self._ui.connectionList.currentIndex()
        self._open_dialog(connection_id=self._ui.connectionList.itemData(index), index=index)

    def clone_connection(self) -> None:
        """Add a connection starting from the selected one's settings (allowed while it is connected)."""
        index = self._ui.connectionList.currentIndex()
        self._open_dialog(connection_id=self._ui.connectionList.itemData(index), index=index, clone=True)

    def _open_dialog(self, connection_id: int | None, index: int, clone: bool = False) -> None:
        AddOrEditConnectionDialog(
            connection_id=connection_id,
            connection_index=index,
            parent=self._window,
            on_test=self._test_connection,
            clone=clone,
        ).exec()

    def _test_connection(self, connection: Connection, report: Callable[[str], None]) -> None:
        """Try ``connection`` in the background and report the outcome, good or bad, as text."""
        self._ws.tasks.run(
            partial(check_connection, connection),
            on_success=report,
            on_error=lambda error: report(feedback.describe_error(error)),
        )

    def delete_connection(self) -> None:
        index = self._ui.connectionList.currentIndex()
        if not delete_connection(self._ui.connectionList.itemData(index)):
            feedback.warn(self._window, "Can not delete connection.")
            return
        self._ui.connectionList.removeItem(index)
        QMessageBox.information(
            self._window, "Success", "delete connection successfully.", QMessageBox.StandardButton.Ok
        )


def _close_discarded_server(server: ConnectedServer | None) -> None:
    """A connect result nobody will use (window closed, superseded) still owns an open session."""
    if server is not None:
        server.session.close()


def _db_label(db: int, keys: int) -> str:
    return f"db{db} ({keys})"
