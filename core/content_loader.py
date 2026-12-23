"""Everything shown when a key is opened, fetched in one call so it can run off the UI thread."""

from dataclasses import dataclass

from redis import Redis

from core.codec import to_display
from core.redis_data_handler.redis_data_handler import DEFAULT_PAGE_SIZE, ContentKind, Page, StringValue
from core.redis_data_handler.redis_data_handler_factory import get_handler


class KeyNotFoundError(LookupError):
    def __init__(self, key: bytes):
        super().__init__(f"key {to_display(key)!r} no longer exists")
        self.key = key


@dataclass(frozen=True)
class LoadedContent:
    key: bytes
    key_type: str
    ttl: int
    value: StringValue | Page


def load_content(
    r: Redis,
    key: bytes,
    *,
    view: str,
    key_type: str | None = None,
    cursor: int = 0,
    count: int = DEFAULT_PAGE_SIZE,
    match: str = "*",
    value_range: tuple[str, str] = ("-", "+"),
) -> LoadedContent:
    """Type (unless already known), TTL and the string value or one page of rows.

    Raises KeyNotFoundError if the key is gone, UnsupportedTypeError for types Reedis cannot show.
    """
    if key_type is None:
        key_type = to_display(r.type(key))
        if key_type == "none":
            raise KeyNotFoundError(key)
    handler = get_handler(key_type)
    ttl = r.ttl(key)
    if handler.kind is ContentKind.STRING:
        value = handler.load(r, key, view)
    else:
        value = handler.load_page(r, key, cursor, count=count, match=match, value_range=value_range)
    return LoadedContent(key, key_type, ttl, value)
