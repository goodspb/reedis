from abc import ABC, abstractmethod

from PySide6.QtCore import QModelIndex
from PySide6.QtGui import QStandardItem
from redis import Redis

from common.raw_item import RAW_ROLE, cell_value, text_to_bytes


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
        """Apply the edit at ``index``; ``old_row`` holds the row's values from before the edit."""

    # --- helpers for table-based types ---

    @property
    def _model(self):
        return self.window.ui.contentTable.model()

    def _append_row(self, items: list[QStandardItem]) -> None:
        self._model.appendRow(items)

    def _cell(self, row: int, column: int = 0):
        return cell_value(self._model, row, column)

    def _commit_cell(self, index: QModelIndex) -> bytes:
        """Bytes of the text just typed into ``index``; also stores them as the cell's new raw value."""
        new_raw = text_to_bytes(index.data())
        self._model.setData(index, new_raw, RAW_ROLE)
        return new_raw
