import json
import logging
from functools import partial

from PySide6.QtCore import QModelIndex, QPoint, Qt
from PySide6.QtGui import QAction, QCursor, QStandardItemModel
from PySide6.QtWidgets import QHeaderView, QMainWindow, QMenu, QMessageBox
from redis import Redis

from common.constant import CONNECT_BTN, CONNECTED_LABEL, DISCONNECT_BTN
from common.raw_item import RAW_ROLE, cell_value, raw_item
from core.codec import to_display
from core.content_loader import KeyNotFoundError, LoadedContent, load_content
from core.database_handler import delete_connection, get_connection, get_connections
from core.redis_data_handler.redis_data_handler import (
    DEFAULT_PAGE_SIZE,
    NameTakenError,
    Page,
    StringValue,
    typed_bytes,
)
from core.redis_data_handler.redis_data_handler_factory import UnsupportedTypeError, get_handler
from core.redis_handler import (
    ConnectedServer,
    RedisSession,
    apply_ttl,
    connect_and_describe,
    get_keys,
)
from dialog.add_key_dialog import AddKeyDialog
from dialog.add_member_dialog import AddMemberDialog
from dialog.add_or_edit_connection_dialog import AddOrEditConnectionDialog
from dialog.contact_dialog import ContactDialog
from ui.ui_main import Ui_MainWindow
from window.content_view import append_page, clear_table
from window.task_runner import TaskRunner

logger = logging.getLogger(__name__)

STACK_INFO, STACK_STRING, STACK_TABLE = 0, 1, 2
# TaskRunner channels: a newer request on a channel makes older results stale.
CHANNEL_CONNECT, CHANNEL_KEYS, CHANNEL_CONTENT = "connect", "keys", "content"

# Important:
# You need to run the following command to generate the ui_form.py file
#     pyside6-uic main.ui -o ui_form.py, or
#     pyside2-uic main.ui -o ui_form.py


class MainWindow(QMainWindow):
    def __init__(self, parent=None, app=None, tasks: TaskRunner | None = None):
        super().__init__(parent)
        self.app = app
        # Redis calls run here, off the UI thread.
        self.tasks = tasks if tasks is not None else TaskRunner(self)

        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)

        self.ui.actionAdd.triggered.connect(self.add_or_edit_button_clicked)
        self.ui.actionContact.triggered.connect(self.contact_menu_clicked)

        self.ui.connectButton.clicked.connect(self.connect_button_clicked)
        self.ui.addButton.clicked.connect(self.add_or_edit_button_clicked)
        self.ui.editButton.clicked.connect(self.add_or_edit_button_clicked)
        self.ui.deleteButton.clicked.connect(self.delete_button_clicked)
        self.ui.saveContentButton.clicked.connect(self.save_content_clicked)
        self.ui.refreshContentButton.clicked.connect(self.refresh_content_clicked)
        self.ui.loadMoreKeyButton.clicked.connect(self.load_more_key_clicked)
        self.ui.loadMoreContentButton.clicked.connect(self.load_more_content_clicked)
        self.ui.addKeyButton.clicked.connect(self.add_or_edit_key_clicked)
        self.ui.refreshKeysButton.clicked.connect(self.refresh_key_clicked)
        self.init_connection_list()
        self.ui.connectionList.activated.connect(self.connection_changed)
        self.ui.dbList.activated.connect(self.db_list_selected)
        self.ui.searchInput.returnPressed.connect(self._search_input_key)

        info_table_model = QStandardItemModel()
        info_table_header = self.ui.infoTable.horizontalHeader()
        info_table_header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.ui.infoTable.setModel(info_table_model)
        self.ui.infoSearchLineEdit.textChanged.connect(self.info_search_text_changed)

        self.ui.keyList.clicked.connect(self.key_click)
        self.ui.keyList.doubleClicked.connect(self.key_double_clicked)
        self.ui.keyList.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.ui.keyList.customContextMenuRequested[QPoint].connect(self.key_list_menu)
        key_list_model = QStandardItemModel()
        key_list_model.dataChanged.connect(self.key_edited)
        self.ui.keyList.setModel(key_list_model)
        self.key_list_cursor = 0

        self.ui.contentTable.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.ui.contentTable.customContextMenuRequested[QPoint].connect(self.table_content_list_menu)
        self.ui.contentTable.doubleClicked.connect(self.table_content_double_clicked)
        content_table_model = QStandardItemModel()
        content_table_header = self.ui.contentTable.horizontalHeader()
        content_table_header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        content_table_model.dataChanged.connect(self.table_content_edit)
        self.ui.contentTable.setModel(content_table_model)
        self.content_cursor: int | None = 0  # next page of the shown collection; None once exhausted

        self.ui.addMemberButton.clicked.connect(self.add_member_clicked)
        self.ui.contentTypeList.activated.connect(self.content_type_list_selected)
        self.ui.maxLabel.hide()
        self.ui.maxLineEdit.hide()
        self.ui.minLabel.hide()
        self.ui.minLineEdit.hide()
        self.ui.maxLineEdit.returnPressed.connect(self.stream_min_or_max_press)
        self.ui.minLineEdit.returnPressed.connect(self.stream_min_or_max_press)
        self.ui.scanSearchLineEdit.hide()
        self.ui.scanSearchLineEdit.returnPressed.connect(self.refresh_content_clicked)

        self.key_editing_old = None
        self.table_content_editing_old = None
        self.connected_redis = None
        self.current_db = 0
        # connection id -> open session; every session here must be closed exactly once.
        self.sessions: dict[int, RedisSession] = {}
        # connection id -> INFO / db count fetched at connect time (filtered locally by the info search).
        self.servers: dict[int, ConnectedServer] = {}
        if app is not None:
            # Cmd+Q / app.quit() can end the event loop without a closeEvent.
            app.aboutToQuit.connect(self.close_all_sessions)
        self.shown_redis_key = None

    def contact_menu_clicked(self):
        contact_dialog = ContactDialog(parent=self)
        contact_dialog.exec()

    def init_connection_list(self):
        connections = get_connections()
        if not connections:
            return
        for connection in connections:
            key = connection.name if connection.name else f"{connection.host}:{connection.port}"
            self.ui.connectionList.addItem(key, connection.id)

    def _current_redis(self) -> Redis | None:
        """Client bound to the selected db (never SELECT: it only switches one pooled connection)."""
        session = self.sessions.get(self.connected_redis)
        return session.client_for_db(self.current_db) if session else None

    def _close_session(self, connection_id) -> None:
        self.servers.pop(connection_id, None)
        session = self.sessions.pop(connection_id, None)
        if session is not None:
            session.close()

    def close_all_sessions(self) -> None:
        self.tasks.cancel_all()  # late results must not touch closed sessions or a closed window
        for connection_id in list(self.sessions):
            self._close_session(connection_id)
        self.connected_redis = None

    def closeEvent(self, event):
        self.close_all_sessions()
        self.tasks.shutdown(wait_ms=0)
        super().closeEvent(event)

    def _set_status(self, message: str = "") -> None:
        if message:
            self.statusBar().showMessage(message)
        else:
            self.statusBar().clearMessage()

    def _on_task_error(self, error: BaseException) -> None:
        self._set_status()
        if isinstance(error, (KeyNotFoundError, UnsupportedTypeError)):
            message = str(error)
        else:
            logger.error("redis operation failed", exc_info=error)
            message = f"Redis error: {error}"
        QMessageBox.warning(self, "Error", message, QMessageBox.StandardButton.Ok)

    def connection_changed(self, index):
        print(f"connection changed: {index}")
        clicked_index = self.ui.connectionList.itemData(index)
        if clicked_index not in self.sessions:
            self._clear_connection_info()
            return
        self.connected_redis = clicked_index
        self._load_connection_info()

    def connect_button_clicked(self, s):
        print("connect_button_clicked", s)
        current_index = self.ui.connectionList.currentIndex()
        current_data = self.ui.connectionList.itemData(current_index)
        current_text = self.ui.connectionList.itemText(current_index)
        print(f"current_index: {current_index}, current_data: {current_data}, current_text: {current_text}")

        if self.ui.connectButton.text() == DISCONNECT_BTN:
            self.connected_redis = None
            self._close_session(current_data)
            self._clear_connection_info()
            return

        current_connection = get_connection(current_data)
        if not current_connection:
            QMessageBox.warning(self, "Error", "Can not connect to redis.", QMessageBox.StandardButton.Ok)
            return

        self.ui.connectButton.setEnabled(False)  # no second connect while this one is in flight
        self._set_status(f"Connecting to {current_text}…")
        self.tasks.run(
            partial(connect_and_describe, current_connection),
            on_success=partial(self._on_connected, current_data, current_index, current_text),
            on_error=self._on_connect_failed,
            on_discard=_close_discarded_server,
            channel=CHANNEL_CONNECT,
        )

    def _on_connected(self, connection_id, index: int, text: str, server: ConnectedServer | None) -> None:
        self.ui.connectButton.setEnabled(True)
        self._set_status()
        if server is None:
            QMessageBox.warning(self, "Error", "Can not connect to redis.", QMessageBox.StandardButton.Ok)
            return
        self.sessions[connection_id] = server.session
        self.servers[connection_id] = server
        self.ui.connectionList.setItemText(index, text + CONNECTED_LABEL)
        if self.ui.connectionList.currentIndex() == index:  # user may have switched meanwhile
            self.connected_redis = connection_id
            self._load_connection_info()

    def _on_connect_failed(self, error: BaseException) -> None:
        self.ui.connectButton.setEnabled(True)
        self._on_task_error(error)

    def _load_connection_info(self):
        server = self.servers[self.connected_redis]
        self.ui.connectButton.setText(DISCONNECT_BTN)
        self.ui.deleteButton.setDisabled(True)
        self.ui.editButton.setDisabled(True)
        self._show_info(server.info)

        self.ui.dbList.clear()
        for db_idx in range(server.db_count):
            name = f"db{db_idx}"
            self.ui.dbList.addItem(f"{name} ({server.info.get(name, {}).get('keys', 0)})", db_idx)
        self.current_db = 0
        self._search_input_key()

    def _clear_connection_info(self):
        self.tasks.cancel(CHANNEL_KEYS)
        self.tasks.cancel(CHANNEL_CONTENT)
        self.ui.deleteButton.setDisabled(False)
        self.ui.editButton.setDisabled(False)
        self.ui.connectButton.setText(CONNECT_BTN)
        self.ui.connectionList.setItemText(
            self.ui.connectionList.currentIndex(), self.ui.connectionList.currentText().replace(CONNECTED_LABEL, "")
        )
        self.ui.dbList.clear()
        self.ui.keyList.model().removeRows(0, self.ui.keyList.model().rowCount())
        self.ui.infoTable.model().removeRows(0, self.ui.infoTable.model().rowCount())
        self.ui.contentTable.model().removeRows(0, self.ui.contentTable.model().rowCount())

    def info_search_text_changed(self):
        server = self.servers.get(self.connected_redis)
        if server is not None:
            self._show_info(server.info)

    def _show_info(self, info_list: dict) -> None:
        self.ui.stackedContents.setCurrentIndex(STACK_INFO)
        model = self.ui.infoTable.model()
        model.removeRows(0, model.rowCount())
        model.removeColumns(0, model.columnCount())
        model.setHorizontalHeaderLabels(["Key", "Value"])
        index = model.rowCount()
        search = self.ui.infoSearchLineEdit.text()
        for k, v in info_list.items():
            if search and k.find(search) == -1:
                continue
            model.insertRow(index)
            model.setData(model.index(index, 0), k)
            if isinstance(v, dict):
                v = json.dumps(v)
            model.setData(model.index(index, 1), v)
            index += 1

    def add_or_edit_button_clicked(self):
        button = self.sender()
        print(button.text() + " was clicked")
        connection_id = None
        current_index = 0
        if str(button.text()).lower() == "edit":
            current_index = self.ui.connectionList.currentIndex()
            connection_id = self.ui.connectionList.itemData(current_index)
            print(f"add_or_edit_button_clicked, connection_id:{connection_id}, current_index:{current_index}")
        add_connection_dialog = AddOrEditConnectionDialog(
            connection_id=connection_id, connection_index=current_index, parent=self
        )
        add_connection_dialog.exec()

    def delete_button_clicked(self, s):
        print("add_button_clicked", s)
        current_index = self.ui.connectionList.currentIndex()
        current_data = self.ui.connectionList.itemData(current_index)
        res = delete_connection(current_data)
        if not res:
            QMessageBox.warning(self, "Error", "Can not delete connection.", QMessageBox.StandardButton.Ok)
            return
        self.ui.connectionList.removeItem(current_index)
        QMessageBox.information(self, "Success", "delete connection successfully.", QMessageBox.StandardButton.Ok)

    def db_list_selected(self, index):
        server = self.servers.get(self.connected_redis)
        if server is None or not 0 <= index < server.db_count:
            return
        self.current_db = index
        self._search_input_key()

    def _search_input_key(self, from_start=True):
        if not self.connected_redis:
            return
        model = self.ui.keyList.model()
        if from_start:
            # remove all rows
            model.removeRows(0, model.rowCount())
            self.key_list_cursor = 0
            self.ui.loadMoreKeyButton.setDisabled(False)
        if self.key_list_cursor == -1:
            return
        r = self._current_redis()
        search_input = self.ui.searchInput.text()
        match = f"*{search_input}*" if search_input else "*"
        self._set_status("Loading keys…")
        self.tasks.run(
            partial(get_keys, r, self.key_list_cursor, match, DEFAULT_PAGE_SIZE),
            on_success=self._on_keys_loaded,
            on_error=self._on_task_error,
            channel=CHANNEL_KEYS,
        )

    def _on_keys_loaded(self, result: tuple[int, list[bytes]]) -> None:
        self._set_status()
        new_cursor, keys = result
        if new_cursor == 0:
            self.key_list_cursor = -1
            self.ui.loadMoreKeyButton.setDisabled(True)
        else:
            self.key_list_cursor = new_cursor
        model = self.ui.keyList.model()
        for key in keys:
            model.appendRow(raw_item(key))

    def key_click(self, index):
        if not self.connected_redis:
            return
        # The type is fetched with the content, in the background.
        self._update_content(self._current_redis(), index.data(RAW_ROLE), None)

    def key_double_clicked(self, index: QModelIndex):
        print(f"key_double_clicked: {index}")
        self.key_editing_old = index.data(RAW_ROLE)

    def key_edited(self, index: QModelIndex):
        print(f"key_edited: {index}")
        old_key, self.key_editing_old = self.key_editing_old, None
        r = self._current_redis()
        if old_key is None or not r:
            return
        new_key = typed_bytes(index.data())
        model = self.ui.keyList.model()
        # key_editing_old is already cleared, so the setData calls below do not re-enter the rename.
        if not r.renamenx(old_key, new_key):  # RENAME would silently overwrite the existing key
            self._warn_name_taken(new_key)
            model.setData(index, to_display(old_key))
            return
        model.setData(index, new_key, RAW_ROLE)

    def key_list_menu(self, point):
        print(f"key_list_menu: {point}")
        popMenu = QMenu()
        popMenu.addAction(QAction("delete", self, triggered=self.key_delete))
        popMenu.exec(QCursor.pos())

    def key_delete(self):
        current_index = self.ui.keyList.currentIndex()
        current_data = current_index.data(RAW_ROLE)
        print(f"key_delete: {current_index}, {current_data!r}")
        r = self._current_redis()
        if not r:
            return
        r.delete(current_data)
        self._search_input_key()

    def _update_content(self, r, key, key_type, from_start=True):
        """Load ``key`` (its type too if ``key_type`` is None) in the background, then show it."""
        if not from_start and self.content_cursor is None:
            return
        match_text = self.ui.scanSearchLineEdit.text()
        work = partial(
            load_content,
            r,
            key,
            view=self.ui.contentTypeList.currentText(),
            key_type=key_type,
            cursor=0 if from_start else self.content_cursor,
            count=DEFAULT_PAGE_SIZE,
            match=f"*{match_text}*" if match_text else "*",
            value_range=(self.ui.minLineEdit.text(), self.ui.maxLineEdit.text()),
        )
        self._set_status("Loading…")
        self.tasks.run(
            work,
            on_success=partial(self._on_content_loaded, from_start),
            on_error=self._on_task_error,
            channel=CHANNEL_CONTENT,
        )

    def _on_content_loaded(self, from_start: bool, loaded: LoadedContent) -> None:
        self._set_status()
        self.shown_redis_key = {"key": loaded.key, "type": loaded.key_type}
        self.ui.typeShowInput.setText(loaded.key_type)
        self.ui.ttlShowEditInput.setText(str(loaded.ttl))
        handler = get_handler(loaded.key_type)
        self.ui.scanSearchLineEdit.setVisible(handler.supports_match)
        for widget in (self.ui.minLabel, self.ui.minLineEdit, self.ui.maxLabel, self.ui.maxLineEdit):
            widget.setVisible(handler.supports_range)
        if isinstance(loaded.value, StringValue):
            self._show_string(loaded.value)
        else:
            self._show_page(loaded.value, from_start)

    def _show_string(self, value: StringValue) -> None:
        self.ui.stackedContents.setCurrentIndex(STACK_STRING)
        self.ui.sizeLabel.setText(f"Size: {value.size}")
        # setPlainText: setText would interpret values that look like HTML.
        self.ui.contentStrEdit.setPlainText(value.text)
        self.ui.contentStrEdit.setReadOnly(not value.editable)

    def _show_page(self, page: Page, from_start: bool) -> None:
        self.ui.stackedContents.setCurrentIndex(STACK_TABLE)
        model = self.ui.contentTable.model()
        if from_start:
            clear_table(model)
        self.content_cursor = page.next_cursor
        self.ui.loadMoreContentButton.setEnabled(page.next_cursor is not None)
        append_page(model, page)

    def load_more_content_clicked(self):
        r = self._current_redis()
        redis_key = self.shown_redis_key
        if not r or not redis_key:
            return
        self._update_content(r, redis_key["key"], redis_key["type"], False)

    def save_content_clicked(self):
        r = self._current_redis()
        redis_key = self.shown_redis_key
        if not r or not redis_key:
            return
        print(f"save_content_clicked redis_key: {redis_key}")
        # set ttl
        ttl_text = self.ui.ttlShowEditInput.text()
        print(f"text ttl:{ttl_text}")
        if ttl_text != "-1" and not ttl_text.isdigit():
            QMessageBox.warning(self, "Error", "TTL must be digit.", QMessageBox.StandardButton.Ok)
            return
        ttl = int(ttl_text)
        # set content only for strings shown losslessly (read-only views would overwrite the real bytes)
        if redis_key["type"] == "string" and not self.ui.contentStrEdit.isReadOnly():
            get_handler("string").save(r, redis_key["key"], self.ui.contentStrEdit.toPlainText(), ttl)
        else:
            apply_ttl(r, redis_key["key"], ttl)

    def refresh_content_clicked(self):
        r = self._current_redis()
        redis_key = self.shown_redis_key
        if not r or not redis_key:
            return
        self._update_content(r, redis_key["key"], redis_key["type"])

    def load_more_key_clicked(self):
        self._search_input_key(from_start=False)

    def add_or_edit_key_clicked(self):
        if not self.connected_redis:
            return
        r = self._current_redis()
        add_key_dialog = AddKeyDialog(r, parent=self)
        add_key_dialog.exec()

    def refresh_key_clicked(self):
        self._search_input_key()

    def add_member_clicked(self):
        r = self._current_redis()
        redis_key = self.shown_redis_key
        if not r or not redis_key:
            return
        add_member_dialog = AddMemberDialog(r, redis_key, parent=self)
        add_member_dialog.exec()

    def content_type_list_selected(self):
        self.refresh_content_clicked()

    def table_content_list_menu(self, point):
        print(f"table_content_list_menu: {point}")
        popMenu = QMenu()
        popMenu.addAction(QAction("copy", self, triggered=self.table_content_copy))
        popMenu.addAction(QAction("delete", self, triggered=self.table_content_delete))
        popMenu.exec(QCursor.pos())

    def table_content_copy(self):
        current_index = self.ui.contentTable.currentIndex()
        current_data = self.ui.contentTable.model().data(current_index)
        print(f"table_content_copy current index: {current_index}, current data: {current_data}")
        cb = self.app.clipboard()
        cb.setText(current_data)

    def table_content_delete(self):
        current_index: QModelIndex = self.ui.contentTable.currentIndex()
        print(f"table_content_delete row: {current_index.row()}")
        r = self._current_redis()
        redis_key = self.shown_redis_key
        if not r or not redis_key:
            return
        key = redis_key["key"]
        key_type = redis_key["type"]
        # use redis data handler
        model = self.ui.contentTable.model()
        row = current_index.row()
        values = tuple(cell_value(model, row, column) for column in range(model.columnCount()))
        get_handler(key_type).delete_row(r, key, row, values)
        self._update_content(r, key, key_type)

    def stream_min_or_max_press(self):
        self.refresh_content_clicked()

    def table_content_double_clicked(self, index: QModelIndex):
        print(f"table_content_double_clicked, row:{index.row()}, column: {index.column()}, data:{index.data()}")
        model = self.ui.contentTable.model()
        # Raw bytes of the row before the edit; handlers need them to rewrite renamed fields/members.
        self.table_content_editing_old = [cell_value(model, index.row(), c) for c in range(model.columnCount())]
        print(f"table_content_editing_old: {self.table_content_editing_old}")

    def table_content_edit(self, index: QModelIndex):
        print(f"key_edited, row:{index.row()}, column: {index.column()}, data:{index.data()}")
        # Clear first: handlers update the cell's raw bytes, which emits dataChanged again.
        old_row, self.table_content_editing_old = self.table_content_editing_old, None
        r = self._current_redis()
        redis_key = self.shown_redis_key
        if old_row is None or not r or not redis_key:
            return
        key = redis_key["key"]
        key_type = redis_key["type"]
        model = self.ui.contentTable.model()
        try:
            stored = get_handler(key_type).edit_cell(r, key, index.row(), index.column(), str(index.data()), old_row)
        except NameTakenError as error:
            self._warn_name_taken(error.name)
            model.setData(index, to_display(old_row[index.column()]))
            return
        if isinstance(stored, bytes):
            model.setData(index, stored, RAW_ROLE)

    def _warn_name_taken(self, name: bytes) -> None:
        QMessageBox.warning(
            self, "Error", f"'{to_display(name)}' already exists; nothing was changed.", QMessageBox.StandardButton.Ok
        )


def _close_discarded_server(server: ConnectedServer | None) -> None:
    """A connect result nobody will use (window closed, superseded) still owns an open session."""
    if server is not None:
        server.session.close()
