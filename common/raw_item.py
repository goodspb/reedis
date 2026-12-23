"""Qt items that keep the original Redis bytes next to their display text."""

from PySide6.QtCore import QAbstractItemModel, Qt
from PySide6.QtGui import QStandardItem

from core.codec import is_text, to_display

# Original bytes of a key/field/member/value. Redis calls must use this, never the display text.
RAW_ROLE = Qt.ItemDataRole.UserRole + 1


def raw_item(raw: bytes, editable: bool = True) -> QStandardItem:
    """Item showing ``raw`` as text. Undecodable bytes are always read-only: editing would corrupt them."""
    item = QStandardItem(to_display(raw))
    item.setData(raw, RAW_ROLE)
    item.setEditable(editable and is_text(raw))
    return item


def value_item(value, editable: bool = True) -> QStandardItem:
    """Item for a non-bytes value (e.g. a zset score), keeping its Python type for display."""
    item = QStandardItem()
    item.setData(value, Qt.ItemDataRole.DisplayRole)
    item.setEditable(editable)
    return item


def cell_value(model: QAbstractItemModel, row: int, column: int = 0):
    """Original bytes of a raw cell, otherwise its display value."""
    index = model.index(row, column)
    raw = index.data(RAW_ROLE)
    return raw if raw is not None else index.data()


def text_to_bytes(text) -> bytes:
    """Bytes for a value the user typed (edits are only allowed on UTF-8 cells)."""
    return str(text).encode("utf-8")
