from redis import Redis

from core.redis_data_handler.redis_data_handler import ContentKind, StringValue
from core.value_format import render_string


class StringHandler:
    kind = ContentKind.STRING
    supports_match = False
    supports_range = False

    def load(self, r: Redis, key: bytes, view: str) -> StringValue:
        raw = r.get(key) or b""
        shown = render_string(raw, view)
        return StringValue(shown.text, shown.lossless, len(raw), shown.encoding)

    def save(self, r: Redis, key: bytes, text: str, ttl: int) -> None:
        """Store ``text``; ``ttl`` -1 means no expiry."""
        r.set(key, text, ex=ttl if ttl != -1 else None)
