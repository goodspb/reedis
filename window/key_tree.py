"""The key list's rows: keys grouped into folders by ":", or one flat list."""

from PySide6.QtCore import QModelIndex, QObject, Qt
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QTreeView

from common.raw_item import RAW_ROLE, raw_item
from core.codec import to_display
from core.key_path import SEPARATOR, split_key

FOLDER_ROLE = RAW_ROLE + 1  # raw bytes of a folder's path, e.g. b"user:1"; None on keys
SORT_ROLE = RAW_ROLE + 2
_FOLDERS_FIRST, _KEYS_LAST = "0", "1"


class KeyDelegate(QStyledItemDelegate):
    """Paints a key without its folders. The item keeps the full name, which is what a rename edits."""

    def initStyleOption(self, option, index) -> None:
        super().initStyleOption(option, index)
        folder = index.parent().data(FOLDER_ROLE)
        if folder is not None and index.data(FOLDER_ROLE) is None:
            option.text = option.text.removeprefix(to_display(folder + SEPARATOR))


class KeyTree(QObject):
    def __init__(self, view: QTreeView):
        super().__init__(view)
        self._view = view
        self._model = QStandardItemModel(view)
        self._model.setSortRole(SORT_ROLE)
        style = view.style()
        self._folder_icon = style.standardIcon(QStyle.StandardPixmap.SP_DirIcon)
        self._key_icon = style.standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        self._folders: dict[bytes, QStandardItem] = {}
        self._expanded: frozenset[bytes] = frozenset()  # folders the user opened; survives reloads
        self._recording = True  # False while the tree itself expands folders
        self._grouped = True
        view.setModel(self._model)
        view.setItemDelegate(KeyDelegate(view))
        view.expanded.connect(self._on_expanded)
        view.collapsed.connect(self._on_collapsed)

    @property
    def model(self) -> QStandardItemModel:
        return self._model

    # --- content ---------------------------------------------------------------------------

    def add_keys(self, keys: list[bytes], expand_all: bool = False) -> None:
        """Add ``keys``; ``expand_all`` opens every folder without remembering them as opened by the user."""
        if not self._grouped:
            for key in keys:
                self._model.appendRow(self._key_item(key))
            return
        known = frozenset(self._folders)
        for key in keys:
            self._parent_of(key).appendRow(self._key_item(key))
        self._model.sort(0)
        self._recording = False
        try:
            if expand_all:
                self._view.expandAll()
            else:
                for path in self._expanded & (self._folders.keys() - known):
                    self._view.expand(self._folders[path].index())
        finally:
            self._recording = True

    def clear(self) -> None:
        self._folders = {}
        self._model.removeRows(0, self._model.rowCount())

    def expand_all(self) -> None:
        self._view.expandAll()
        self._expanded |= self._folders.keys()  # expandAll does not report each folder

    def collapse_all(self) -> None:
        self._view.collapseAll()
        self.forget_expanded()

    def forget_expanded(self) -> None:
        self._expanded = frozenset()

    def set_grouped(self, grouped: bool, expand_all: bool = False) -> None:
        """Switch between folders and a flat list, with the keys already loaded."""
        keys = _keys_below(self._model.invisibleRootItem())
        self._grouped = grouped
        self._view.setRootIsDecorated(grouped)
        self.clear()
        self.add_keys(keys, expand_all)

    def remove_keys(self, keys: list[bytes]) -> None:
        """Remove the rows of ``keys``, and folders left empty; nothing is selected afterwards."""
        # First, or Qt moves the selection to a neighbour of each removed row (which the next delete would
        # hit), and updating a large selection row by row is slow.
        self._view.selectionModel().clear()
        gone = frozenset(keys)
        for parent in [self._model.invisibleRootItem(), *self._folders.values()]:
            for row in reversed(range(parent.rowCount())):
                if parent.child(row).data(RAW_ROLE) in gone:
                    parent.removeRow(row)
        for path in sorted(self._folders, key=len, reverse=True):  # children before their parents
            if path in self._folders:
                self._drop_if_empty(self._folders[path])

    def key_renamed(self, index: QModelIndex, new_key: bytes) -> None:
        """The key at ``index`` is now ``new_key``: move it to the folder it belongs in."""
        if not self._grouped:
            self._model.setData(index, new_key, RAW_ROLE)
            return
        was_current = index == self._view.currentIndex()
        old = self._model.itemFromIndex(index)
        folder = old.parent()
        (folder or self._model.invisibleRootItem()).removeRow(old.row())
        item = self._key_item(new_key)
        self._parent_of(new_key).appendRow(item)
        self._drop_if_empty(folder)
        self._model.sort(0)
        if was_current:
            self._view.setCurrentIndex(item.index())

    # --- folders ---------------------------------------------------------------------------

    def _parent_of(self, key: bytes) -> QStandardItem:
        """The folder ``key`` belongs in, created with its parents if missing."""
        parent = self._model.invisibleRootItem()
        path = None
        for segment in split_key(key)[:-1]:
            path = segment if path is None else path + SEPARATOR + segment
            folder = self._folders.get(path)
            if folder is None:
                folder = self._folder_item(path, segment)
                parent.appendRow(folder)
                self._folders[path] = folder
            parent = folder
        return parent

    def _key_item(self, key: bytes) -> QStandardItem:
        item = raw_item(key)
        if self._grouped:  # lines the name up with the folders next to it
            item.setIcon(self._key_icon)
        item.setData(_KEYS_LAST + to_display(key), SORT_ROLE)
        item.setData(to_display(key), Qt.ItemDataRole.ToolTipRole)
        return item

    def _folder_item(self, path: bytes, name: bytes) -> QStandardItem:
        item = QStandardItem(to_display(name))
        item.setIcon(self._folder_icon)
        item.setEditable(False)
        item.setData(path, FOLDER_ROLE)
        item.setData(_FOLDERS_FIRST + to_display(name), SORT_ROLE)
        return item

    def _drop_if_empty(self, folder: QStandardItem | None) -> None:
        while folder is not None and folder.rowCount() == 0:
            parent = folder.parent()
            del self._folders[folder.data(FOLDER_ROLE)]
            (parent or self._model.invisibleRootItem()).removeRow(folder.row())
            folder = parent

    def _on_expanded(self, index: QModelIndex) -> None:
        if self._recording:
            self._expanded |= {index.data(FOLDER_ROLE)}

    def _on_collapsed(self, index: QModelIndex) -> None:
        if self._recording:
            self._expanded -= {index.data(FOLDER_ROLE)}


def _keys_below(item: QStandardItem) -> list[bytes]:
    keys = []
    for row in range(item.rowCount()):
        child = item.child(row)
        key = child.data(RAW_ROLE)
        keys += _keys_below(child) if key is None else [key]
    return keys
