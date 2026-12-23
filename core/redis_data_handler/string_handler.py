import json
import logging
import pprint

from redis import Redis

from core.codec import is_text, to_display
from core.redis_data_handler.redis_data_handler import ContentKind, StringValue
from core.safe_pickle import BlockedPickleError, safe_loads

logger = logging.getLogger(__name__)


def render_string(raw: bytes, view: str) -> tuple[str, bool]:
    """Text to show for a string value in the given view, and whether saving that text back is lossless."""
    if view == "Json" and is_text(raw):
        try:
            return json.dumps(json.loads(raw), indent=4, ensure_ascii=False), True
        except ValueError:
            logger.info("value is not valid JSON; showing it raw")
    elif view == "Django":
        try:
            # A representation of the object, not the value: never editable.
            return pprint.pformat(safe_loads(raw)), False
        except BlockedPickleError as error:
            notice = f"# Pickle not loaded: it references {error.global_name}, which Reedis does not load for safety."
            return f"{notice}\n\n{to_display(raw)}", False
        except Exception:
            logger.info("value is not a Django pickle; showing it raw", exc_info=True)
    return to_display(raw), is_text(raw)


class StringHandler:
    kind = ContentKind.STRING
    supports_match = False
    supports_range = False

    def load(self, r: Redis, key: bytes, view: str) -> StringValue:
        raw = r.get(key) or b""
        text, editable = render_string(raw, view)
        return StringValue(text, editable, len(raw))

    def save(self, r: Redis, key: bytes, text: str, ttl: int) -> None:
        """Store ``text``; ``ttl`` -1 means no expiry."""
        r.set(key, text, ex=ttl if ttl != -1 else None)
