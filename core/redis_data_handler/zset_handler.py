from redis import Redis

from core.redis_data_handler.redis_data_handler import (
    DEFAULT_PAGE_SIZE,
    Cell,
    NameTakenError,
    Page,
    TableHandler,
    typed_bytes,
)

MEMBER, SCORE = 0, 1


class ZsetHandler(TableHandler):
    supports_match = True

    def load_page(
        self, r: Redis, key: bytes, cursor: int, *, count: int = DEFAULT_PAGE_SIZE, match: str = "*", **_
    ) -> Page:
        next_cursor, members = r.zscan(key, cursor, match, count)
        rows = tuple((Cell.raw(member), Cell(score)) for member, score in members)
        return Page(("Member", "Score"), rows, next_cursor or None)

    def delete_row(self, r: Redis, key: bytes, row: int, values: tuple) -> None:
        r.zrem(key, values[MEMBER])

    def edit_cell(self, r: Redis, key: bytes, row: int, column: int, text: str, old_row: tuple) -> bytes | float:
        if column == SCORE:
            score = float(text)
            r.zadd(key, {old_row[MEMBER]: score})
            return score
        new_member = typed_bytes(text)
        if not r.zadd(key, {new_member: float(old_row[SCORE])}, nx=True):
            raise NameTakenError(new_member)
        r.zrem(key, old_row[MEMBER])
        return new_member
