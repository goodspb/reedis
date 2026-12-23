from PySide6.QtCore import QModelIndex

from common.raw_item import raw_item, value_item
from core.redis_data_handler.redis_data_handler import NameTakenError, RedisDataHandler

MEMBER, SCORE = 0, 1


class ZsetHandler(RedisDataHandler):
    def update_content(self, key: bytes, *args, **kw):
        count = kw.get("count", 100)
        scan_search_keyword = kw.get("scan_search_keyword")
        self.window.ui.scanSearchLineEdit.show()
        self.window.ui.stackedContents.setCurrentIndex(2)
        if self.window.current_cursor == -1:
            return
        cursor, lst = self.r.zscan(key, self.window.current_cursor, scan_search_keyword, count)
        if cursor == 0:
            self.window.current_cursor = -1
            self.window.ui.loadMoreContentButton.setDisabled(True)
        else:
            self.window.current_cursor = cursor
        self._model.setHorizontalHeaderLabels(["Member", "Score"])
        for member, score in lst:
            self._append_row([raw_item(member), value_item(score)])

    def delete_content(self, key: bytes, row: int):
        self.r.zrem(key, self._cell(row, MEMBER))

    def edit_content(self, key: bytes, index: QModelIndex, old_row: list):
        if index.column() == MEMBER:
            new_member = self._typed_bytes(index)
            if not self.r.zadd(key, {new_member: float(old_row[SCORE])}, nx=True):
                raise NameTakenError(new_member)
            self.r.zrem(key, old_row[MEMBER])
            self._store_raw(index, new_member)
        else:
            self.r.zadd(key, {self._cell(index.row(), MEMBER): float(index.data())})
