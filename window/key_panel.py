"""The keys of the selected db: search, filter, paging, rename, delete, add. Rows and folders: key_tree.py."""

from collections.abc import Callable
from functools import partial
from itertools import chain

from PySide6.QtCore import QModelIndex, QObject, QPersistentModelIndex, QPoint, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import QAbstractItemView, QMainWindow, QMenu
from redis import Redis

from common.constant import CONNECTED_LABEL
from common.raw_item import RAW_ROLE
from core.codec import is_text, to_display
from core.django_key import find_cache_keys, find_django_keys, is_cache_session, parse_django_key
from core.key_writer import create_key, delete_keys, rename_key
from core.redis_data_handler.redis_data_handler import DEFAULT_PAGE_SIZE, typed_bytes
from core.redis_handler import KeyCursor, get_keys
from dialog.add_key_dialog import AddKeyDialog
from dialog.clear_django_cache_dialog import ClearDjangoCacheDialog
from dialog.find_django_key_dialog import FindDjangoKeyDialog
from ui.ui_main import Ui_MainWindow
from window import feedback
from window.key_tree import KeyTree
from window.workspace import CHANNEL_FIND, CHANNEL_KEYS, Workspace

SCAN_DONE = -1  # key cursor once SCAN has returned every key
MAX_NAMES_SHOWN = 10  # in the question before deleting several keys
DELETED_MESSAGE_MS = 3000

FindPage = Callable[[KeyCursor], tuple[KeyCursor, list[bytes]]]
OnFound = Callable[[list[bytes]], None]


class KeyPanel(QObject):
    # The user opened a key (its raw bytes).
    key_selected = Signal(bytes)
    # A key of the shown db was renamed (old and new raw bytes).
    key_renamed = Signal(bytes, bytes)
    # Keys of the shown db were deleted (list of raw bytes).
    keys_deleted = Signal(list)
    # The number of keys may have changed: the list is loaded again, or keys were deleted.
    counts_outdated = Signal()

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
        ui.actionClearDjangoCache.triggered.connect(self.ask_django_cache)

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
        self._ui.actionClearDjangoCache.setDisabled(read_only)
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
        self.counts_outdated.emit()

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
        r = self._ws.current_redis()
        if r:
            find = partial(find_django_keys, r, name.encode())
            self._find_pages(f"Looking for {name}…", find, partial(self._on_django_key_searched, name))

    def _on_django_key_searched(self, name: str, found: list[bytes]) -> None:
        if not found:
            feedback.warn(self._window, f"No Django cache key named '{name}' in db{self._ws.db}.")
            return
        self._show_found(name, found)
        if len(found) == 1:
            self._tree.select(found[0])
            self.key_selected.emit(found[0])

    def _find_pages(
        self, status: str, find: FindPage, on_found: OnFound, cursor: KeyCursor = 0, pages: tuple[list[bytes], ...] = ()
    ) -> None:
        """Look through the whole db with ``find``, then call ``on_found`` with every key it returned.

        Page by page, so that listing keys or showing another db stops it, however large the db is.
        """
        feedback.set_status(self._window, status)
        self._ws.tasks.run(
            partial(find, cursor),
            on_success=partial(self._on_page_searched, status, find, on_found, pages),
            on_error=partial(feedback.show_task_error, self._window),
            channel=CHANNEL_FIND,
        )

    def _on_page_searched(
        self,
        status: str,
        find: FindPage,
        on_found: OnFound,
        pages: tuple[list[bytes], ...],
        result: tuple[KeyCursor, list[bytes]],
    ) -> None:
        cursor, keys = result
        pages = (*pages, keys) if keys else pages
        if cursor != 0:
            self._find_pages(status, find, on_found, cursor, pages)
            return
        feedback.set_status(self._window)
        on_found(list(dict.fromkeys(chain.from_iterable(pages))))  # SCAN may return a key twice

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

    # --- clearing a Django cache ------------------------------------------------------------

    def ask_django_cache(self) -> None:
        """Ask which cache to clear, suggesting that of the selected key."""
        if not self._ws.connection_id or self._ws.read_only:
            return
        keys = self.selected_keys()
        shown = parse_django_key(keys[0]) if len(keys) == 1 else None
        if shown and is_text(shown.prefix):
            suggested = {"prefix": shown.prefix.decode(), "version": str(shown.version)}
        else:
            suggested = {}
        ClearDjangoCacheDialog(on_submit=self.clear_django_cache, parent=self._window, **suggested).exec()

    def clear_django_cache(self, prefix: str, version: int | None) -> None:
        """Delete the cache keys of a KEY_PREFIX and version (None: every version), after asking."""
        r = self._ws.current_redis()
        if not r or self._ws.read_only:
            return
        find = partial(find_cache_keys, r, prefix.encode(), version)
        self._find_pages("Looking for cache keys…", find, partial(self._confirm_clearing, r, prefix, version))

    def _confirm_clearing(self, r: Redis, prefix: str, version: int | None, keys: list[bytes]) -> None:
        cache = [f"KEY_PREFIX: {prefix or '(none)'}", f"Version: {'every version' if version is None else version}"]
        if not keys:
            feedback.warn(self._window, f"No Django cache keys in db{self._ws.db} with {', '.join(cache)}.")
            return
        connections = self._ui.connectionList
        server = connections.itemText(connections.findData(self._ws.connection_id)).removesuffix(CONNECTED_LABEL)
        if feedback.confirm(self._window, _clear_question(keys, [f"Connection: {server}, db{self._ws.db}", *cache])):
            self._delete(r, keys)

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
        self._delete(r, keys)

    def _delete(self, r: Redis, keys: list[bytes]) -> None:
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
        self.counts_outdated.emit()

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
    return "\n".join([f"Delete {_count(keys)}? This can not be undone.", "", *_some_names(keys)])


def _clear_question(keys: list[bytes], cache: list[str]) -> str:
    sessions = sum(map(is_cache_session, keys))
    warning = [f"{sessions} session{'' if sessions == 1 else 's'} among them: those users will be signed out.", ""]
    return "\n".join(
        [
            f"Delete {_count(keys)}? This can not be undone.",
            "",
            *cache,
            "",
            *(warning if sessions else []),
            *_some_names(keys),
        ]
    )


def _count(keys: list[bytes]) -> str:
    return f"{len(keys)} key{'' if len(keys) == 1 else 's'}"


def _some_names(keys: list[bytes]) -> list[str]:
    names = [to_display(key) for key in keys[:MAX_NAMES_SHOWN]]
    more = len(keys) - MAX_NAMES_SHOWN
    return [*names, f"…and {more} more"] if more > 0 else names
