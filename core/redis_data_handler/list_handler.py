import logging
import uuid

from redis import Redis

from core.redis_data_handler.redis_data_handler import DEFAULT_PAGE_SIZE, Cell, Page, TableHandler, typed_bytes

logger = logging.getLogger(__name__)


class ListHandler(TableHandler):
    def load_page(self, r: Redis, key: bytes, cursor: int, *, count: int = DEFAULT_PAGE_SIZE, **_) -> Page:
        # The cursor is the offset of the first row, so table row == list index.
        items = r.lrange(key, cursor, cursor + count - 1)
        rows = tuple((Cell.raw(item),) for item in items)
        return Page(("Value",), rows, cursor + count if len(items) == count else None)

    def delete_row(self, r: Redis, key: bytes, row: int, values: tuple) -> None:
        """Delete by position: LREM removes by value, so mark the slot with a unique value first."""
        if r.lindex(key, row) != values[0]:
            logger.warning("list %r changed since it was loaded; not deleting row %d", key, row)
            return
        marker = f"__reedis_deleted_{uuid.uuid4().hex}__"
        pipe = r.pipeline(transaction=True)
        pipe.lset(key, row, marker)
        pipe.lrem(key, 1, marker)
        pipe.execute()

    def edit_cell(self, r: Redis, key: bytes, row: int, column: int, text: str, old_row: tuple) -> bytes:
        new_raw = typed_bytes(text)
        r.lset(key, row, new_raw)
        return new_raw
