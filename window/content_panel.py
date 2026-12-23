"""The opened key: its value (string editor or paged table), TTL, and edits to it."""

from functools import partial

from PySide6.QtCore import QModelIndex, QObject, QPoint, Qt
from PySide6.QtGui import QAction, QCursor, QGuiApplication, QStandardItemModel
from PySide6.QtWidgets import QHeaderView, QMainWindow, QMenu

from common.raw_item import RAW_ROLE, cell_value
from core.codec import to_display
from core.content_loader import LoadedContent, load_content
from core.redis_data_handler.redis_data_handler import DEFAULT_PAGE_SIZE, NameTakenError, Page, StringValue
from core.redis_data_handler.redis_data_handler_factory import get_handler
from core.redis_handler import apply_ttl
from dialog.add_member_dialog import AddMemberDialog
from ui.ui_main import Ui_MainWindow
from window import feedback
from window.content_view import append_page, clear_table
from window.workspace import CHANNEL_CONTENT, STACK_STRING, STACK_TABLE, Workspace

NO_EXPIRY = "-1"


class ContentPanel(QObject):
    def __init__(self, window: QMainWindow, ui: Ui_MainWindow, workspace: Workspace):
        super().__init__(window)
        self._window = window
        self._ui = ui
        self._ws = workspace
        self.shown_key: dict | None = None  # {"key": raw bytes, "type": redis type} of the opened key
        self._cursor: int | None = 0  # next page of the shown collection; None once exhausted
        self._editing_row = None  # raw bytes of the row being edited, before the edit

        ui.saveContentButton.clicked.connect(self.save)
        ui.refreshContentButton.clicked.connect(self.refresh)
        ui.loadMoreContentButton.clicked.connect(self.load_more)
        ui.addMemberButton.clicked.connect(self.add_member)
        ui.contentTypeList.activated.connect(self.refresh)
        ui.scanSearchLineEdit.returnPressed.connect(self.refresh)
        ui.minLineEdit.returnPressed.connect(self.refresh)
        ui.maxLineEdit.returnPressed.connect(self.refresh)
        for widget in (ui.minLabel, ui.minLineEdit, ui.maxLabel, ui.maxLineEdit, ui.scanSearchLineEdit):
            widget.hide()

        ui.contentTable.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        ui.contentTable.customContextMenuRequested[QPoint].connect(self._menu)
        ui.contentTable.doubleClicked.connect(self.begin_edit)
        ui.contentTable.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        model = QStandardItemModel()
        model.dataChanged.connect(self._edited)
        ui.contentTable.setModel(model)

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
        feedback.set_status(self._window, "Loading…")
        self._ws.tasks.run(
            work,
            on_success=partial(self._on_loaded, from_start),
            on_error=partial(feedback.show_task_error, self._window),
            channel=CHANNEL_CONTENT,
        )

    def refresh(self) -> None:
        if self.shown_key:
            self.load(self.shown_key["key"], self.shown_key["type"])

    def load_more(self) -> None:
        if self.shown_key:
            self.load(self.shown_key["key"], self.shown_key["type"], from_start=False)

    def clear(self) -> None:
        self._ws.tasks.cancel(CHANNEL_CONTENT)
        model = self._ui.contentTable.model()
        model.removeRows(0, model.rowCount())

    def _on_loaded(self, from_start: bool, loaded: LoadedContent) -> None:
        feedback.set_status(self._window)
        self.shown_key = {"key": loaded.key, "type": loaded.key_type}
        self._ui.typeShowInput.setText(loaded.key_type)
        self._ui.ttlShowEditInput.setText(str(loaded.ttl))
        handler = get_handler(loaded.key_type)
        self._ui.scanSearchLineEdit.setVisible(handler.supports_match)
        for widget in (self._ui.minLabel, self._ui.minLineEdit, self._ui.maxLabel, self._ui.maxLineEdit):
            widget.setVisible(handler.supports_range)
        if isinstance(loaded.value, StringValue):
            self._show_string(loaded.value)
        else:
            self._show_page(loaded.value, from_start)

    def _show_string(self, value: StringValue) -> None:
        self._ui.stackedContents.setCurrentIndex(STACK_STRING)
        self._ui.sizeLabel.setText(f"Size: {value.size}")
        # setPlainText: setText would interpret values that look like HTML.
        self._ui.contentStrEdit.setPlainText(value.text)
        self._ui.contentStrEdit.setReadOnly(not value.editable)

    def _show_page(self, page: Page, from_start: bool) -> None:
        self._ui.stackedContents.setCurrentIndex(STACK_TABLE)
        model = self._ui.contentTable.model()
        if from_start:
            clear_table(model)
        self._cursor = page.next_cursor
        self._ui.loadMoreContentButton.setEnabled(page.next_cursor is not None)
        append_page(model, page)

    # --- editing ---------------------------------------------------------------------------

    def save(self) -> None:
        """Write the TTL, and the string value when it is shown losslessly."""
        r = self._ws.current_redis()
        if not r or not self.shown_key:
            return
        ttl_text = self._ui.ttlShowEditInput.text()
        if ttl_text != NO_EXPIRY and not ttl_text.isdigit():
            feedback.warn(self._window, "TTL must be digit.")
            return
        ttl = int(ttl_text)
        key = self.shown_key["key"]
        # Read-only views (non-UTF-8, rendered pickles…) would overwrite the real bytes.
        if self.shown_key["type"] == "string" and not self._ui.contentStrEdit.isReadOnly():
            get_handler("string").save(r, key, self._ui.contentStrEdit.toPlainText(), ttl)
        else:
            apply_ttl(r, key, ttl)

    def add_member(self) -> None:
        r = self._ws.current_redis()
        if r and self.shown_key:
            AddMemberDialog(r, self.shown_key, on_added=self.refresh, parent=self._window).exec()

    def _menu(self, _point: QPoint) -> None:
        menu = QMenu()
        menu.addAction(QAction("copy", self, triggered=self.copy_current_cell))
        menu.addAction(QAction("delete", self, triggered=self.delete_current_row))
        menu.exec(QCursor.pos())

    def copy_current_cell(self) -> None:
        index = self._ui.contentTable.currentIndex()
        QGuiApplication.clipboard().setText(self._ui.contentTable.model().data(index))

    def delete_current_row(self) -> None:
        r = self._ws.current_redis()
        if not r or not self.shown_key:
            return
        model = self._ui.contentTable.model()
        row = self._ui.contentTable.currentIndex().row()
        values = tuple(cell_value(model, row, column) for column in range(model.columnCount()))
        get_handler(self.shown_key["type"]).delete_row(r, self.shown_key["key"], row, values)
        self.refresh()

    def begin_edit(self, index: QModelIndex) -> None:
        model = self._ui.contentTable.model()
        # Raw bytes of the row before the edit; handlers need them to rewrite renamed fields/members.
        self._editing_row = [cell_value(model, index.row(), column) for column in range(model.columnCount())]

    def _edited(self, index: QModelIndex) -> None:
        # Cleared first: handlers update the cell's raw bytes, which emits dataChanged again.
        old_row, self._editing_row = self._editing_row, None
        r = self._ws.current_redis()
        if old_row is None or not r or not self.shown_key:
            return
        model = self._ui.contentTable.model()
        handler = get_handler(self.shown_key["type"])
        try:
            stored = handler.edit_cell(
                r, self.shown_key["key"], index.row(), index.column(), str(index.data()), old_row
            )
        except NameTakenError as error:
            feedback.warn_name_taken(self._window, error.name)
            model.setData(index, to_display(old_row[index.column()]))
            return
        if isinstance(stored, bytes):
            model.setData(index, stored, RAW_ROLE)
