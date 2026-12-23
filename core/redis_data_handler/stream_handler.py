import json

from PySide6.QtCore import QModelIndex
from PySide6.QtGui import QStandardItem

from common.raw_item import raw_item
from core.codec import to_display
from core.redis_data_handler.redis_data_handler import RedisDataHandler

ENTRY_ID = 0


class StreamHandler(RedisDataHandler):
    def update_content(self, key: bytes, *args, **kw):
        ui = self.window.ui
        for widget in (ui.maxLabel, ui.maxLineEdit, ui.minLabel, ui.minLineEdit):
            widget.show()
        ui.stackedContents.setCurrentIndex(2)
        # stream does not support pagination
        ui.loadMoreContentButton.setDisabled(True)
        entries = self.r.xrange(key, ui.minLineEdit.text(), ui.maxLineEdit.text())
        self._model.setHorizontalHeaderLabels(["ID", "Value"])
        for entry_id, fields in entries:
            shown = json.dumps({to_display(k): to_display(v) for k, v in fields.items()}, ensure_ascii=False)
            value = QStandardItem(shown)
            value.setEditable(False)
            self._append_row([raw_item(entry_id, editable=False), value])

    def delete_content(self, key: bytes, row: int):
        self.r.xdel(key, self._cell(row, ENTRY_ID))

    def edit_content(self, key: bytes, index: QModelIndex, old_row: list):
        return
