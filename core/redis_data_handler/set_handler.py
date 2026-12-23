from PySide6.QtCore import QModelIndex

from common.raw_item import raw_item
from core.redis_data_handler.redis_data_handler import NameTakenError, RedisDataHandler


class SetHandler(RedisDataHandler):
    def update_content(self, key: bytes, *args, **kw):
        count = kw.get("count", 100)
        scan_search_keyword = kw.get("scan_search_keyword")
        self.window.ui.scanSearchLineEdit.show()
        self.window.ui.stackedContents.setCurrentIndex(2)
        if self.window.current_cursor == -1:
            return
        cursor, lst = self.r.sscan(key, self.window.current_cursor, scan_search_keyword, count)
        if cursor == 0:
            self.window.current_cursor = -1
            self.window.ui.loadMoreContentButton.setDisabled(True)
        else:
            self.window.current_cursor = cursor
        self._model.setHorizontalHeaderLabels(["Value"])
        for member in lst:
            self._append_row([raw_item(member)])

    def delete_content(self, key: bytes, row: int):
        self.r.srem(key, self._cell(row))

    def edit_content(self, key: bytes, index: QModelIndex, old_row: list):
        new_raw = self._typed_bytes(index)
        if not self.r.sadd(key, new_raw):  # 0 added: already a member
            raise NameTakenError(new_raw)
        self.r.srem(key, old_row[0])
        self._store_raw(index, new_raw)
