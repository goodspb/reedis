from PySide6.QtCore import QModelIndex

from common.raw_item import raw_item
from core.redis_data_handler.redis_data_handler import NameTakenError, RedisDataHandler

FIELD, VALUE = 0, 1


class HashHandler(RedisDataHandler):
    def update_content(self, key: bytes, *args, **kw):
        count = kw.get("count", 100)
        scan_search_keyword = kw.get("scan_search_keyword")
        self.window.ui.scanSearchLineEdit.show()
        self.window.ui.stackedContents.setCurrentIndex(2)
        if self.window.current_cursor == -1:
            return
        cursor, lst = self.r.hscan(key, self.window.current_cursor, scan_search_keyword, count)
        if cursor == 0:
            self.window.current_cursor = -1
            self.window.ui.loadMoreContentButton.setDisabled(True)
        else:
            self.window.current_cursor = cursor
        self._model.setHorizontalHeaderLabels(["Key", "Value"])
        for field, value in lst.items():
            self._append_row([raw_item(field), raw_item(value)])

    def delete_content(self, key: bytes, row: int):
        self.r.hdel(key, self._cell(row, FIELD))

    def edit_content(self, key: bytes, index: QModelIndex, old_row: list):
        new_raw = self._typed_bytes(index)
        if index.column() == FIELD:
            # HSETNX: refuse atomically instead of overwriting an existing field.
            if not self.r.hsetnx(key, new_raw, old_row[VALUE]):
                raise NameTakenError(new_raw)
            self.r.hdel(key, old_row[FIELD])
        else:
            self.r.hset(key, self._cell(index.row(), FIELD), new_raw)
        self._store_raw(index, new_raw)
