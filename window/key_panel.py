"""The keys of the selected db: search, paging, rename, delete, add. Rows and folders: key_tree.py."""

from functools import partial

from PySide6.QtCore import QModelIndex, QObject, QPersistentModelIndex, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import QAbstractItemView, QMainWindow, QMenu

from common.raw_item import RAW_ROLE
from core.codec import to_display
from core.key_writer import create_key, rename_key
from core.redis_data_handler.redis_data_handler import DEFAULT_PAGE_SIZE, typed_bytes
from core.redis_handler import KeyCursor, get_keys
from dialog.add_key_dialog import AddKeyDialog
from ui.ui_main import Ui_MainWindow
from window import feedback
from window.key_tree import FOLDER_ROLE, KeyTree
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
        self._cursor: KeyCursor = 0
        self._searching = False  # the listed keys are search results
        self._renaming = None  # raw bytes of the key being renamed
        self._updating = False  # True while the panel itself writes to the model (not a user edit)

        ui.searchInput.returnPressed.connect(self.refresh)
        ui.refreshKeysButton.clicked.connect(self.refresh)
        ui.loadMoreKeyButton.clicked.connect(self.load_more)
        ui.addKeyButton.clicked.connect(self.add_key)

        ui.keyList.clicked.connect(self.key_clicked)
        ui.keyList.doubleClicked.connect(self.begin_rename)
        ui.keyList.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        ui.keyList.customContextMenuRequested[QPoint].connect(self._menu)
        self._tree = KeyTree(ui.keyList)
        self._tree.model.dataChanged.connect(self._renamed)
        ui.treeCheckBox.toggled.connect(self._set_grouped)
        ui.expandAllButton.clicked.connect(self._tree.expand_all)
        ui.collapseAllButton.clicked.connect(self._tree.collapse_all)
        self._edit_triggers = ui.keyList.editTriggers()  # as designed, for writable connections

    def set_read_only(self, read_only: bool) -> None:
        self._ui.addKeyButton.setDisabled(read_only)
        self._ui.keyList.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers if read_only else self._edit_triggers
        )

    # --- listing ---------------------------------------------------------------------------

    def search(self, from_start: bool = True) -> None:
        """(Re)load keys matching the search box; with ``from_start=False``, the next page."""
        if not self._ws.connection_id:
            return
        if from_start:
            self._tree.clear()
            self._cursor = 0
            self._ui.loadMoreKeyButton.setDisabled(False)
        if self._cursor == SCAN_DONE:
            return
        text = self._ui.searchInput.text()
        self._searching = bool(text)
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

    def _on_keys_loaded(self, result: tuple[KeyCursor, list[bytes]]) -> None:
        feedback.set_status(self._window)
        cursor, keys = result
        self._cursor = SCAN_DONE if cursor == 0 else cursor
        self._ui.loadMoreKeyButton.setDisabled(cursor == 0)
        self._tree.add_keys(keys, expand_all=self._searching)  # search results must not hide in folders

    def clear(self) -> None:
        self._ws.tasks.cancel(CHANNEL_KEYS)
        self._tree.clear()
        self._tree.forget_expanded()

    def _set_grouped(self, grouped: bool) -> None:
        self._tree.set_grouped(grouped, expand_all=self._searching)
        self._ui.expandAllButton.setEnabled(grouped)
        self._ui.collapseAllButton.setEnabled(grouped)

    def key_clicked(self, index: QModelIndex) -> None:
        key = index.data(RAW_ROLE)  # None: a folder
        if self._ws.connection_id and key is not None:
            self.key_selected.emit(key)

    # --- editing (writes run in the background) ------------------------------------------

    def begin_rename(self, index: QModelIndex) -> None:
        self._renaming = index.data(RAW_ROLE)

    def _renamed(self, index: QModelIndex) -> None:
        if self._updating:
            return
        old_key, self._renaming = self._renaming, None
        r = self._ws.current_redis()
        if old_key is None or not r:
            return
        new_key = typed_bytes(index.data())
        row = QPersistentModelIndex(index)  # survives reordering; invalid once the list is reloaded
        feedback.run_write(
            self._window,
            self._ws.tasks,
            partial(rename_key, r, old_key, new_key),
            on_success=partial(self._on_renamed, row, old_key, new_key),
            on_error=partial(self._on_rename_failed, row, old_key),
        )

    def _on_renamed(self, row: QPersistentModelIndex, old_key: bytes, new_key: bytes, renamed: bool) -> None:
        if not renamed:
            feedback.warn_name_taken(self._window, new_key)
            self._restore_name(row, old_key)
            return
        if not row.isValid():  # the list was reloaded meanwhile
            return
        self._updating = True
        try:
            self._tree.key_renamed(QModelIndex(row), new_key)
        finally:
            self._updating = False

    def _on_rename_failed(self, row: QPersistentModelIndex, old_key: bytes, error: BaseException) -> None:
        feedback.show_task_error(self._window, error)
        self._restore_name(row, old_key)

    def _restore_name(self, row: QPersistentModelIndex, old_key: bytes) -> None:
        if not row.isValid():  # the list was reloaded meanwhile
            return
        self._updating = True
        try:
            self._tree.model.setData(row, to_display(old_key), Qt.ItemDataRole.EditRole)
        finally:
            self._updating = False

    def _menu(self, _point: QPoint) -> None:
        on_folder = self._ui.keyList.currentIndex().data(FOLDER_ROLE) is not None
        if self._ws.read_only or on_folder:  # deleting a key is all the menu offers
            return
        menu = QMenu()
        menu.addAction(QAction("delete", self, triggered=self.delete_current))
        menu.exec(QCursor.pos())

    def delete_current(self) -> None:
        r = self._ws.current_redis()
        key = self._ui.keyList.currentIndex().data(RAW_ROLE)
        if not r or key is None:
            return
        feedback.run_write(self._window, self._ws.tasks, partial(r.delete, key), on_success=lambda _: self.refresh())

    def add_key(self) -> None:
        if self._ws.connection_id:
            AddKeyDialog(on_submit=self.create_key, parent=self._window).exec()

    def create_key(self, name: str, key_type: str) -> None:
        r = self._ws.current_redis()
        if not r:
            return
        feedback.run_write(
            self._window, self._ws.tasks, partial(create_key, r, name, key_type), on_success=lambda _: self.refresh()
        )
