from abc import ABC, abstractmethod

from PySide6.QtCore import QModelIndex
from PySide6.QtGui import QStandardItem
from redis import Redis

from common.raw_item import RAW_ROLE, cell_value, text_to_bytes
from core.codec import to_display


class NameTakenError(Exception):
    """A rename was refused because the target field/member/key already exists."""

    def __init__(self, name: bytes):
        super().__init__(f"{to_display(name)!r} already exists")
        self.name = name


class RedisDataHandler(ABC):
    """Shows and edits one Redis data type in the main window.

    Table cells carry the original bytes in RAW_ROLE; every Redis call must use those, not the display text.
    """

    def __init__(self, r: Redis, window):
        self.r = r
        self.window = window

    @abstractmethod
    def update_content(self, key: bytes, *args, **kw):
        pass

    @abstractmethod
    def delete_content(self, key: bytes, row: int):
        pass

    @abstractmethod
    def edit_content(self, key: bytes, index: QModelIndex, old_row: list):
        """Apply the edit at ``index``; ``old_row`` holds the row's values from before the edit.

        Raises NameTakenError (having changed nothing) when a rename targets an existing name.
        """

    # --- helpers for table-based types ---

    @property
    def _model(self):
        return self.window.ui.contentTable.model()

    def _append_row(self, items: list[QStandardItem]) -> None:
        self._model.appendRow(items)

    def _cell(self, row: int, column: int = 0):
        return cell_value(self._model, row, column)

    @staticmethod
    def _typed_bytes(index: QModelIndex) -> bytes:
        """Bytes of the text just typed into ``index``."""
        return text_to_bytes(index.data())

    def _store_raw(self, index: QModelIndex, raw: bytes) -> None:
        """Record ``raw`` as the cell's value once Redis has accepted it."""
        self._model.setData(index, raw, RAW_ROLE)
