from redis import Redis

from core.redis_data_handler.redis_data_handler import (
    DEFAULT_PAGE_SIZE,
    Cell,
    NameTakenError,
    Page,
    TableHandler,
    typed_bytes,
)

FIELD, VALUE = 0, 1


class HashHandler(TableHandler):
    supports_match = True

    def load_page(
        self, r: Redis, key: bytes, cursor: int, *, count: int = DEFAULT_PAGE_SIZE, match: str = "*", **_
    ) -> Page:
        next_cursor, mapping = r.hscan(key, cursor, match, count)
        rows = tuple((Cell.raw(field), Cell.raw(value)) for field, value in mapping.items())
        return Page(("Key", "Value"), rows, next_cursor or None)

    def delete_row(self, r: Redis, key: bytes, row: int, values: tuple) -> None:
        r.hdel(key, values[FIELD])

    def edit_cell(self, r: Redis, key: bytes, row: int, column: int, text: str, old_row: tuple) -> bytes:
        new_raw = typed_bytes(text)
        if column == FIELD:
            # HSETNX: refuse atomically instead of overwriting an existing field.
            if not r.hsetnx(key, new_raw, old_row[VALUE]):
                raise NameTakenError(new_raw)
            r.hdel(key, old_row[FIELD])
        else:
            r.hset(key, old_row[FIELD], new_raw)
        return new_raw
