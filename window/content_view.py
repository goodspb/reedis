"""Rendering the data layer's Page / Cell objects into Qt models."""

from PySide6.QtGui import QStandardItem, QStandardItemModel

from common.raw_item import raw_item, value_item
from core.redis_data_handler.redis_data_handler import Cell, Page


def cell_item(cell: Cell) -> QStandardItem:
    if isinstance(cell.value, bytes):
        return raw_item(cell.value, editable=cell.editable)
    return value_item(cell.value, editable=cell.editable)


def append_page(model: QStandardItemModel, page: Page) -> None:
    model.setHorizontalHeaderLabels(list(page.headers))
    for row in page.rows:
        model.appendRow([cell_item(cell) for cell in row])


def clear_table(model: QStandardItemModel) -> None:
    model.removeRows(0, model.rowCount())
    model.removeColumns(0, model.columnCount())
