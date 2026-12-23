from redis import Redis

from core.redis_data_handler.redis_data_handler import (
    DEFAULT_PAGE_SIZE,
    Cell,
    NameTakenError,
    Page,
    TableHandler,
    typed_bytes,
)


class SetHandler(TableHandler):
    supports_match = True

    def load_page(
        self, r: Redis, key: bytes, cursor: int, *, count: int = DEFAULT_PAGE_SIZE, match: str = "*", **_
    ) -> Page:
        next_cursor, members = r.sscan(key, cursor, match, count)
        return Page(("Value",), tuple((Cell.raw(m),) for m in members), next_cursor or None)

    def delete_row(self, r: Redis, key: bytes, row: int, values: tuple) -> None:
        r.srem(key, values[0])

    def edit_cell(self, r: Redis, key: bytes, row: int, column: int, text: str, old_row: tuple) -> bytes:
        new_raw = typed_bytes(text)
        if not r.sadd(key, new_raw):  # 0 added: already a member
            raise NameTakenError(new_raw)
        r.srem(key, old_row[0])
        return new_raw
