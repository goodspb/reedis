"""The opened key: its value (string editor or paged table), TTL, and edits to it."""

from functools import partial

from PySide6.QtCore import QModelIndex, QObject, QPersistentModelIndex, QPoint, Qt
from PySide6.QtGui import QAction, QCursor, QGuiApplication, QStandardItemModel
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QMainWindow, QMenu

from common.raw_item import RAW_ROLE, cell_value
from core.codec import to_display
from core.content_loader import LoadedContent, load_content
from core.django_key import parse_django_key
from core.key_writer import NewMember, add_member
from core.redis_data_handler.redis_data_handler import DEFAULT_PAGE_SIZE, NameTakenError, Page, StringValue
from core.redis_data_handler.redis_data_handler_factory import get_handler
from core.redis_handler import apply_ttl
from dialog.add_member_dialog import AddMemberDialog
from ui.ui_main import Ui_MainWindow
from window import feedback
from window.content_view import append_page, clear_table
from window.workspace import CHANNEL_CONTENT, STACK_INFO, STACK_STRING, STACK_TABLE, Workspace

NO_EXPIRY = "-1"
SAVED_MESSAGE, SAVED_MESSAGE_MS = "Saved", 3000


class ContentPanel(QObject):
    def __init__(self, window: QMainWindow, ui: Ui_MainWindow, workspace: Workspace):
        super().__init__(window)
        self._window = window
        self._ui = ui
        self._ws = workspace
        self.shown_key: dict | None = None  # {"key": raw bytes, "type": redis type} of the opened key
        self._loading_key: bytes | None = None  # requested, its content has not arrived yet
        self._shown_text = ""  # the string editor's text as loaded or last saved
        self._cursor: int | None = 0  # next page of the shown collection; None once exhausted
        self._editing_row = None  # raw bytes of the row being edited, before the edit
        self._updating = False  # True while the panel itself writes to the model (not a user edit)

        ui.saveContentButton.clicked.connect(self.save)
        ui.refreshContentButton.clicked.connect(self.refresh)
        ui.loadMoreContentButton.clicked.connect(self.load_more)
        ui.addMemberButton.clicked.connect(self.open_add_member)
        ui.contentTypeList.activated.connect(self.refresh)
        ui.scanSearchLineEdit.returnPressed.connect(self.refresh)
        ui.minLineEdit.returnPressed.connect(self.refresh)
        ui.maxLineEdit.returnPressed.connect(self.refresh)
        for widget in (ui.minLabel, ui.minLineEdit, ui.maxLabel, ui.maxLineEdit, ui.scanSearchLineEdit):
            widget.hide()
        self._show_django_name(b"")

        ui.contentTable.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        ui.contentTable.customContextMenuRequested[QPoint].connect(self._menu)
        ui.contentTable.doubleClicked.connect(self.begin_edit)
        ui.contentTable.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        model = QStandardItemModel()
        model.dataChanged.connect(self._edited)
        ui.contentTable.setModel(model)
        self._edit_triggers = ui.contentTable.editTriggers()  # as designed, for writable connections

    def set_read_only(self, read_only: bool) -> None:
        self._ui.saveContentButton.setDisabled(read_only)
        self._ui.addMemberButton.setDisabled(read_only)
        self._ui.ttlShowEditInput.setReadOnly(read_only)
        self._ui.contentTable.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers if read_only else self._edit_triggers
        )
        # The string editor follows in _show_string: whether it is editable also depends on the value.

    # --- loading ---------------------------------------------------------------------------

    def show_key(self, key: bytes) -> None:
        """Open ``key``; its type is fetched with the content, in the background."""
        self.load(key, None)

    def load(self, key: bytes, key_type: str | None, from_start: bool = True) -> None:
        """Load ``key`` (its type too if ``key_type`` is None) in the background, then show it."""
        r = self._ws.current_redis()
        if not r or (not from_start and self._cursor is None):
            return
        match_text = self._ui.scanSearchLineEdit.text()
        work = partial(
            load_content,
            r,
            key,
            view=self._ui.contentTypeList.currentText(),
            key_type=key_type,
            cursor=0 if from_start else self._cursor,
            count=DEFAULT_PAGE_SIZE,
            match=f"*{match_text}*" if match_text else "*",
            value_range=(self._ui.minLineEdit.text(), self._ui.maxLineEdit.text()),
        )
        self._loading_key = key
        feedback.set_status(self._window, "Loading…")
        self._ws.tasks.run(
            work,
            on_success=partial(self._on_loaded, from_start),
            on_error=self._on_load_failed,
            channel=CHANNEL_CONTENT,
        )

    def refresh(self) -> None:
        if self.shown_key:
            self.load(self.shown_key["key"], self.shown_key["type"])

    def load_more(self) -> None:
        if self.shown_key:
            self.load(self.shown_key["key"], self.shown_key["type"], from_start=False)

    def clear(self) -> None:
        """Close the open key: once another server or db is shown, saving it would write there."""
        self._ws.tasks.cancel(CHANNEL_CONTENT)
        self._loading_key = None
        self.shown_key = None
        self._editing_row = None
        self._cursor = 0
        self._ui.typeShowInput.clear()
        self._ui.ttlShowEditInput.clear()
        self._ui.contentStrEdit.clear()
        clear_table(self._ui.contentTable.model())
        self._ui.stackedContents.setCurrentIndex(STACK_INFO)

    def keys_deleted(self, keys: list[bytes]) -> None:
        if self.shown_key and self.shown_key["key"] in keys:  # saving it would bring it back
            self.clear()

    def key_renamed(self, old_key: bytes, new_key: bytes) -> None:
        """Follow the open key to its new name, keeping unsaved edits: Save would bring the old one back."""
        if self.shown_key and self.shown_key["key"] == old_key:
            self.shown_key = self.shown_key | {"key": new_key}
            if self.shown_key["type"] == "string":
                self._show_django_name(new_key)
        if self._loading_key == old_key:  # it would arrive under the old name, or not be found
            self.show_key(new_key)

    def _on_load_failed(self, error: BaseException) -> None:
        self._loading_key = None
        feedback.show_task_error(self._window, error)

    def _on_loaded(self, from_start: bool, loaded: LoadedContent) -> None:
        self._loading_key = None
        feedback.set_status(self._window)
        self.shown_key = {"key": loaded.key, "type": loaded.key_type}
        self._ui.typeShowInput.setText(loaded.key_type)
        self._ui.ttlShowEditInput.setText(str(loaded.ttl))
        handler = get_handler(loaded.key_type)
        self._ui.scanSearchLineEdit.setVisible(handler.supports_match)
        for widget in (self._ui.minLabel, self._ui.minLineEdit, self._ui.maxLabel, self._ui.maxLineEdit):
            widget.setVisible(handler.supports_range)
        if isinstance(loaded.value, StringValue):
            self._show_django_name(loaded.key)  # Django caches everything as strings
            self._show_string(loaded.value)
        else:
            self._show_page(loaded.value, from_start)

    def _show_django_name(self, key: bytes) -> None:
        """Show the name the code uses for ``key``, if it looks like a Django cache key."""
        django_key = parse_django_key(key)
        self._ui.djangoKeyLabel.setVisible(django_key is not None)
        self._ui.djangoKeyEdit.setVisible(django_key is not None)
        if django_key is None:
            return
        prefix = to_display(django_key.prefix) or "(none)"
        self._ui.djangoKeyEdit.setText(to_display(django_key.name))
        self._ui.djangoKeyEdit.setCursorPosition(0)  # long names: show the start
        self._ui.djangoKeyEdit.setToolTip(f"KEY_PREFIX: {prefix}\nVersion: {django_key.version}")

    def _show_string(self, value: StringValue) -> None:
        self._ui.stackedContents.setCurrentIndex(STACK_STRING)
        self._ui.sizeLabel.setText(f"Size: {value.size}" + (f" ({value.encoding})" if value.encoding else ""))
        # setPlainText: setText would interpret values that look like HTML.
        self._ui.contentStrEdit.setPlainText(value.text)
        self._shown_text = self._ui.contentStrEdit.toPlainText()  # not value.text: Qt changes line ends
        self._ui.contentStrEdit.setReadOnly(self._ws.read_only or not value.editable)

    def _show_page(self, page: Page, from_start: bool) -> None:
        self._ui.stackedContents.setCurrentIndex(STACK_TABLE)
        model = self._ui.contentTable.model()
        if from_start:
            clear_table(model)
        self._cursor = page.next_cursor
        self._ui.loadMoreContentButton.setEnabled(page.next_cursor is not None)
        append_page(model, page)

    # --- editing (writes run in the background) ------------------------------------------

    def save(self) -> None:
        """Write the TTL, and the string value if it was edited."""
        r = self._ws.current_redis()
        if not r or not self.shown_key:
            return
        ttl_text = self._ui.ttlShowEditInput.text()
        if ttl_text != NO_EXPIRY and not ttl_text.isdigit():
            feedback.warn(self._window, "TTL must be digit.")
            return
        ttl = int(ttl_text)
        key = self.shown_key["key"]
        text = self._ui.contentStrEdit.toPlainText()
        # Unedited text may be formatted JSON, and read-only text (non-UTF-8, pickles…) is not the value:
        # writing either would replace the real bytes.
        edited = text != self._shown_text and not self._ui.contentStrEdit.isReadOnly()
        if self.shown_key["type"] == "string" and edited:
            work = partial(get_handler("string").save, r, key, text, ttl)
            on_success = partial(self._on_text_saved, self.shown_key, text)
        else:
            work = partial(apply_ttl, r, key, ttl)
            on_success = self._on_saved
        feedback.run_write(self._window, self._ws.tasks, work, on_success=on_success)

    def _on_text_saved(self, saved_key: dict, text: str, result) -> None:
        if self.shown_key is saved_key:  # not reloaded, nor another key opened, meanwhile
            self._shown_text = text
        self._on_saved(result)

    def _on_saved(self, _result) -> None:
        self._window.statusBar().showMessage(SAVED_MESSAGE, SAVED_MESSAGE_MS)

    def open_add_member(self) -> None:
        if self._ws.current_redis() and self.shown_key:
            AddMemberDialog(self.shown_key["type"], on_submit=self.add_member, parent=self._window).exec()

    def add_member(self, member: NewMember) -> None:
        r = self._ws.current_redis()
        if not r or not self.shown_key:
            return
        work = partial(add_member, r, self.shown_key["key"], self.shown_key["type"], member)
        feedback.run_write(self._window, self._ws.tasks, work, on_success=lambda _: self.refresh())

    def _menu(self, _point: QPoint) -> None:
        menu = QMenu()
        menu.addAction(QAction("copy", self, triggered=self.copy_current_cell))
        if not self._ws.read_only:
            menu.addAction(QAction("delete", self, triggered=self.delete_current_row))
        menu.exec(QCursor.pos())

    def copy_current_cell(self) -> None:
        index = self._ui.contentTable.currentIndex()
        QGuiApplication.clipboard().setText(self._ui.contentTable.model().data(index))

    def delete_current_row(self) -> None:
        r = self._ws.current_redis()
        row = self._ui.contentTable.currentIndex().row()
        if not r or not self.shown_key or row < 0:
            return
        model = self._ui.contentTable.model()
        # Read on the UI thread: the handler checks them so it never deletes a row that changed meanwhile.
        values = tuple(cell_value(model, row, column) for column in range(model.columnCount()))
        work = partial(get_handler(self.shown_key["type"]).delete_row, r, self.shown_key["key"], row, values)
        feedback.run_write(self._window, self._ws.tasks, work, on_success=lambda _: self.refresh())

    def begin_edit(self, index: QModelIndex) -> None:
        model = self._ui.contentTable.model()
        # Raw bytes of the row before the edit; handlers need them to rewrite renamed fields/members.
        self._editing_row = [cell_value(model, index.row(), column) for column in range(model.columnCount())]

    def _edited(self, index: QModelIndex) -> None:
        if self._updating:
            return
        old_row, self._editing_row = self._editing_row, None
        r = self._ws.current_redis()
        if old_row is None or not r or not self.shown_key:
            return
        handler = get_handler(self.shown_key["type"])
        work = partial(
            handler.edit_cell, r, self.shown_key["key"], index.row(), index.column(), str(index.data()), old_row
        )
        cell = QPersistentModelIndex(index)  # invalid once the table is reloaded
        feedback.run_write(
            self._window,
            self._ws.tasks,
            work,
            on_success=partial(self._on_cell_saved, cell),
            on_error=partial(self._on_cell_failed, cell, old_row[index.column()]),
        )

    def _on_cell_saved(self, cell: QPersistentModelIndex, stored) -> None:
        if isinstance(stored, bytes):  # the bytes now in Redis, for the next edit of this cell
            self._set_cell(cell, stored, RAW_ROLE)

    def _on_cell_failed(self, cell: QPersistentModelIndex, old_value: bytes, error: BaseException) -> None:
        if isinstance(error, NameTakenError):
            feedback.warn_name_taken(self._window, error.name)
        else:
            feedback.show_task_error(self._window, error)
        self._set_cell(cell, to_display(old_value), Qt.ItemDataRole.EditRole)

    def _set_cell(self, cell: QPersistentModelIndex, value, role: int) -> None:
        if not cell.isValid():  # the table was reloaded meanwhile
            return
        self._updating = True
        try:
            self._ui.contentTable.model().setData(cell, value, role)
        finally:
            self._updating = False
