import logging
import uuid

from PySide6.QtCore import QModelIndex

from common.raw_item import raw_item
from core.redis_data_handler.redis_data_handler import RedisDataHandler

logger = logging.getLogger(__name__)


class ListHandler(RedisDataHandler):
    def update_content(self, key: bytes, *args, **kw):
        count = kw.get("count", 100)
        self.window.ui.stackedContents.setCurrentIndex(2)
        if self.window.current_cursor == -1:
            return
        lst = self.r.lrange(key, self.window.current_cursor, self.window.current_cursor + count - 1)
        if len(lst) == count:
            self.window.current_cursor += count
        else:
            self.window.ui.loadMoreContentButton.setDisabled(True)
            self.window.current_cursor = -1
        self._model.setHorizontalHeaderLabels(["Value"])
        for item in lst:
            self._append_row([raw_item(item)])

    def delete_content(self, key: bytes, row: int):
        """Delete by position: LREM removes by value, so mark the slot with a unique value first."""
        expected = self._cell(row)
        if self.r.lindex(key, row) != expected:
            logger.warning("list %r changed since it was loaded; not deleting row %d", key, row)
            return
        marker = f"__reedis_deleted_{uuid.uuid4().hex}__"
        pipe = self.r.pipeline(transaction=True)
        pipe.lset(key, row, marker)
        pipe.lrem(key, 1, marker)
        pipe.execute()

    def edit_content(self, key: bytes, index: QModelIndex, old_row: list):
        new_raw = self._typed_bytes(index)
        self.r.lset(key, index.row(), new_raw)
        self._store_raw(index, new_raw)
