"""The keys of the selected db: search, filter, paging, rename, delete, add. Rows and folders: key_tree.py."""

from functools import partial

from PySide6.QtCore import QModelIndex, QObject, QPersistentModelIndex, QPoint, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import QAbstractItemView, QMainWindow, QMenu
from redis import Redis

from common.raw_item import RAW_ROLE
from core.codec import to_display
from core.django_key import find_django_keys
from core.key_writer import create_key, delete_keys, rename_key
from core.redis_data_handler.redis_data_handler import DEFAULT_PAGE_SIZE, typed_bytes
from core.redis_handler import KeyCursor, get_keys
from dialog.add_key_dialog import AddKeyDialog
from dialog.find_django_key_dialog import FindDjangoKeyDialog
from ui.ui_main import Ui_MainWindow
from window import feedback
from window.key_tree import KeyTree
from window.workspace import CHANNEL_FIND, CHANNEL_KEYS, Workspace

SCAN_DONE = -1  # key cursor once SCAN has returned every key
MAX_NAMES_SHOWN = 10  # in the question before deleting several keys
DELETED_MESSAGE_MS = 3000


class KeyPanel(QObject):
    # The user opened a key (its raw bytes).
    key_selected = Signal(bytes)
    # A key of the shown db was renamed (old and new raw bytes).
    key_renamed = Signal(bytes, bytes)
    # Keys of the shown db were deleted (list of raw bytes).
    keys_deleted = Signal(list)

    def __init__(self, window: QMainWindow, ui: Ui_MainWindow, workspace: Workspace):
        super().__init__(window)
        self._window = window
        self._ui = ui
        self._ws = workspace
        self._cursor: KeyCursor = 0
        self._match = ""  # what the listed keys were searched for in Redis; "": every key
        self._renaming = None  # raw bytes of the key being renamed
        self._updating = False  # True while the panel itself writes to the model (not a user edit)

        ui.searchInput.returnPressed.connect(self.search)
        ui.searchInput.textChanged.connect(self._filter)
        ui.refreshKeysButton.clicked.connect(self.refresh)
        ui.loadMoreKeyButton.clicked.connect(self.load_more)
        ui.addKeyButton.clicked.connect(self.add_key)
        ui.actionFindDjangoKey.triggered.connect(self.ask_django_key)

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

    def search(self) -> None:
        """List the keys of the whole db that match the search box."""
        self._match = self._ui.searchInput.text()
        self._tree.set_filter("")  # Redis does the matching
        self.refresh()

    def _filter(self, text: str) -> None:
        """Show only the loaded keys that match ``text``, without asking Redis."""
        if not text and self._match:  # only search results are loaded: back to every key
            self.search()
            return
        self._tree.set_filter(text)

    def refresh(self) -> None:
        """Load the list again from the start."""
        if not self._ws.connection_id:
            return
        self._ws.tasks.cancel(CHANNEL_FIND)
        self._tree.clear()
        self._cursor = 0
        self._ui.loadMoreKeyButton.setDisabled(False)
        self.load_more()

    def load_more(self) -> None:
        """Load the next page of the list."""
        if not self._ws.connection_id or self._cursor == SCAN_DONE:
            return
        match = f"*{self._match}*" if self._match else "*"
        feedback.set_status(self._window, "Loading keys…")
        self._ws.tasks.run(
            partial(get_keys, self._ws.current_redis(), self._cursor, match, DEFAULT_PAGE_SIZE),
            on_success=self._on_keys_loaded,
            on_error=partial(feedback.show_task_error, self._window),
            channel=CHANNEL_KEYS,
        )

    def _on_keys_loaded(self, result: tuple[KeyCursor, list[bytes]]) -> None:
        feedback.set_status(self._window)
        cursor, keys = result
        self._cursor = SCAN_DONE if cursor == 0 else cursor
        self._ui.loadMoreKeyButton.setDisabled(cursor == 0)
        self._tree.add_keys(keys, expand_all=bool(self._match))  # search results must not hide in folders

    def clear(self) -> None:
        self._ws.tasks.cancel(CHANNEL_KEYS)
        self._ws.tasks.cancel(CHANNEL_FIND)
        feedback.set_status(self._window)  # what was cancelled does not clear it
        self._tree.clear()
        self._tree.forget_expanded()

    def _set_grouped(self, grouped: bool) -> None:
        self._tree.set_grouped(grouped, expand_all=bool(self._match))
        self._ui.expandAllButton.setEnabled(grouped)
        self._ui.collapseAllButton.setEnabled(grouped)

    def key_clicked(self, index: QModelIndex) -> None:
        key = index.data(RAW_ROLE)  # None: a folder
        if len(self._ui.keyList.selectionModel().selectedRows()) > 1:  # selecting several, not opening one
            return
        if self._ws.connection_id and key is not None:
            self.key_selected.emit(key)

    # --- finding a Django cache key ---------------------------------------------------------

    def ask_django_key(self) -> None:
        if self._ws.connection_id:
            FindDjangoKeyDialog(on_submit=self.find_django_key, parent=self._window).exec()

    def find_django_key(self, name: str) -> None:
        """Look through the whole db for the key the code calls ``name``, and open it if there is only one."""
        if self._ws.connection_id:
            self._find_page(name, 0, [])

    def _find_page(self, name: str, cursor: KeyCursor, found: list[bytes]) -> None:
        """Page by page, so that listing keys or showing another db stops it, however large the db is."""
        feedback.set_status(self._window, f"Looking for {name}…")
        self._ws.tasks.run(
            partial(find_django_keys, self._ws.current_redis(), name.encode(), cursor),
            on_success=partial(self._on_page_searched, name, found),
            on_error=partial(feedback.show_task_error, self._window),
            channel=CHANNEL_FIND,
        )

    def _on_page_searched(self, name: str, found: list[bytes], result: tuple[KeyCursor, list[bytes]]) -> None:
        cursor, keys = result
        found = list(dict.fromkeys(found + keys))  # SCAN may return a key twice
        if cursor != 0:
            self._find_page(name, cursor, found)
            return
        feedback.set_status(self._window)
        if not found:
            feedback.warn(self._window, f"No Django cache key named '{name}' in db{self._ws.db}.")
            return
        self._show_found(name, found)
        if len(found) == 1:
            self._tree.select(found[0])
            self.key_selected.emit(found[0])

    def _show_found(self, name: str, keys: list[bytes]) -> None:
        """List only ``keys``, like the results of a search for ``name``."""
        self._ws.tasks.cancel(CHANNEL_KEYS)
        with QSignalBlocker(self._ui.searchInput):  # it would filter
            self._ui.searchInput.setText(name)
        self._match = name  # emptying the search box lists every key again
        self._cursor = SCAN_DONE
        self._ui.loadMoreKeyButton.setDisabled(True)
        self._tree.set_filter("")
        self._tree.clear()
        self._tree.add_keys(keys, expand_all=True)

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
            on_success=partial(self._on_renamed, r, row, old_key, new_key),
            on_error=partial(self._on_rename_failed, row, old_key),
        )

    def _on_renamed(self, r: Redis, row: QPersistentModelIndex, old_key: bytes, new_key: bytes, renamed: bool) -> None:
        if not renamed:
            feedback.warn_name_taken(self._window, new_key)
            self._restore_name(row, old_key)
            return
        if r is self._ws.current_redis():  # else another db is shown now; its keys may have the same names
            self.key_renamed.emit(old_key, new_key)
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
        count = len(self.selected_keys())
        if self._ws.read_only or not count:  # deleting keys is all the menu offers
            return
        menu = QMenu()
        label = "delete" if count == 1 else f"delete {count} keys"
        menu.addAction(QAction(label, self, triggered=self.delete_selected))
        menu.exec(QCursor.pos())

    def selected_keys(self) -> list[bytes]:
        """The selected keys. Selected folders do not count: they may hold keys that are not loaded."""
        keys = (index.data(RAW_ROLE) for index in self._ui.keyList.selectionModel().selectedRows())
        return [key for key in keys if key is not None]

    def delete_selected(self) -> None:
        """Delete the selected keys, after asking if there are several."""
        r = self._ws.current_redis()
        keys = self.selected_keys()
        if not r or not keys:
            return
        if len(keys) > 1 and not feedback.confirm(self._window, _delete_question(keys)):
            return
        feedback.run_write(
            self._window,
            self._ws.tasks,
            partial(delete_keys, r, keys),
            on_success=partial(self._on_deleted, r, keys),
            on_error=partial(self._on_delete_failed, r, keys),
        )

    def _on_deleted(self, r: Redis, keys: list[bytes], count: int) -> None:
        self._window.statusBar().showMessage(f"Deleted {count} key{'' if count == 1 else 's'}", DELETED_MESSAGE_MS)
        if r is not self._ws.current_redis():  # another db is shown now; its keys may have the same names
            return
        self._tree.remove_keys(keys)
        self.keys_deleted.emit(keys)

    def _on_delete_failed(self, r: Redis, keys: list[bytes], error: BaseException) -> None:
        feedback.show_task_error(self._window, error)
        if len(keys) > 1 and r is self._ws.current_redis():
            self.refresh()  # some may be gone already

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


def _delete_question(keys: list[bytes]) -> str:
    names = [to_display(key) for key in keys[:MAX_NAMES_SHOWN]]
    if len(keys) > MAX_NAMES_SHOWN:
        names.append(f"…and {len(keys) - MAX_NAMES_SHOWN} more")
    return "\n".join([f"Delete {len(keys)} keys? This can not be undone.", "", *names])
