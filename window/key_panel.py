"""The key list of the selected db: search, paging, rename, delete, add."""

from functools import partial

from PySide6.QtCore import QModelIndex, QObject, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QCursor, QStandardItemModel
from PySide6.QtWidgets import QMainWindow, QMenu

from common.raw_item import RAW_ROLE, raw_item
from core.codec import to_display
from core.redis_data_handler.redis_data_handler import DEFAULT_PAGE_SIZE, typed_bytes
from core.redis_handler import get_keys
from dialog.add_key_dialog import AddKeyDialog
from ui.ui_main import Ui_MainWindow
from window import feedback
from window.workspace import CHANNEL_KEYS, Workspace

SCAN_DONE = -1  # key cursor once SCAN has returned every key


class KeyPanel(QObject):
    # The user opened a key (its raw bytes).
    key_selected = Signal(bytes)

    def __init__(self, window: QMainWindow, ui: Ui_MainWindow, workspace: Workspace):
        super().__init__(window)
        self._window = window
        self._ui = ui
        self._ws = workspace
        self._cursor = 0
        self._renaming = None  # raw bytes of the key being renamed

        ui.searchInput.returnPressed.connect(self.refresh)
        ui.refreshKeysButton.clicked.connect(self.refresh)
        ui.loadMoreKeyButton.clicked.connect(self.load_more)
        ui.addKeyButton.clicked.connect(self.add_key)

        ui.keyList.clicked.connect(self.key_clicked)
        ui.keyList.doubleClicked.connect(self.begin_rename)
        ui.keyList.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        ui.keyList.customContextMenuRequested[QPoint].connect(self._menu)
        model = QStandardItemModel()
        model.dataChanged.connect(self._renamed)
        ui.keyList.setModel(model)

    # --- listing ---------------------------------------------------------------------------

    def search(self, from_start: bool = True) -> None:
        """(Re)load keys matching the search box; with ``from_start=False``, the next page."""
        if not self._ws.connection_id:
            return
        if from_start:
            self._clear_rows()
            self._cursor = 0
            self._ui.loadMoreKeyButton.setDisabled(False)
        if self._cursor == SCAN_DONE:
            return
        text = self._ui.searchInput.text()
        match = f"*{text}*" if text else "*"
        feedback.set_status(self._window, "Loading keys…")
        self._ws.tasks.run(
            partial(get_keys, self._ws.current_redis(), self._cursor, match, DEFAULT_PAGE_SIZE),
            on_success=self._on_keys_loaded,
            on_error=partial(feedback.show_task_error, self._window),
            channel=CHANNEL_KEYS,
        )

    def refresh(self) -> None:
        # Not search itself as a slot: clicked(bool) would land in from_start.
        self.search()

    def load_more(self) -> None:
        self.search(from_start=False)

    def _on_keys_loaded(self, result: tuple[int, list[bytes]]) -> None:
        feedback.set_status(self._window)
        cursor, keys = result
        self._cursor = SCAN_DONE if cursor == 0 else cursor
        self._ui.loadMoreKeyButton.setDisabled(cursor == 0)
        model = self._ui.keyList.model()
        for key in keys:
            model.appendRow(raw_item(key))

    def clear(self) -> None:
        self._ws.tasks.cancel(CHANNEL_KEYS)
        self._clear_rows()

    def _clear_rows(self) -> None:
        model = self._ui.keyList.model()
        model.removeRows(0, model.rowCount())

    def key_clicked(self, index: QModelIndex) -> None:
        if self._ws.connection_id:
            self.key_selected.emit(index.data(RAW_ROLE))

    # --- editing ---------------------------------------------------------------------------

    def begin_rename(self, index: QModelIndex) -> None:
        self._renaming = index.data(RAW_ROLE)

    def _renamed(self, index: QModelIndex) -> None:
        # Cleared first, so the setData calls below do not re-enter the rename.
        old_key, self._renaming = self._renaming, None
        r = self._ws.current_redis()
        if old_key is None or not r:
            return
        new_key = typed_bytes(index.data())
        model = self._ui.keyList.model()
        if not r.renamenx(old_key, new_key):  # RENAME would silently overwrite the existing key
            feedback.warn_name_taken(self._window, new_key)
            model.setData(index, to_display(old_key))
            return
        model.setData(index, new_key, RAW_ROLE)

    def _menu(self, _point: QPoint) -> None:
        menu = QMenu()
        menu.addAction(QAction("delete", self, triggered=self.delete_current))
        menu.exec(QCursor.pos())

    def delete_current(self) -> None:
        r = self._ws.current_redis()
        if not r:
            return
        r.delete(self._ui.keyList.currentIndex().data(RAW_ROLE))
        self.refresh()

    def add_key(self) -> None:
        if self._ws.connection_id:
            AddKeyDialog(self._ws.current_redis(), on_added=self.refresh, parent=self._window).exec()
