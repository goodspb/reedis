import json

from redis import Redis

from core.codec import to_display
from core.redis_data_handler.redis_data_handler import Cell, Page, TableHandler

ENTRY_ID = 0


class StreamHandler(TableHandler):
    supports_range = True

    def load_page(self, r: Redis, key: bytes, cursor: int, *, value_range: tuple[str, str] = ("-", "+"), **_) -> Page:
        # Not paged: the min/max id range bounds the result instead.
        start, end = value_range
        entries = r.xrange(key, start or "-", end or "+")
        rows = tuple(
            (
                Cell.raw(entry_id, editable=False),
                Cell(json.dumps({to_display(k): to_display(v) for k, v in fields.items()}, ensure_ascii=False), False),
            )
            for entry_id, fields in entries
        )
        return Page(("ID", "Value"), rows, None)

    def delete_row(self, r: Redis, key: bytes, row: int, values: tuple) -> None:
        r.xdel(key, values[ENTRY_ID])
