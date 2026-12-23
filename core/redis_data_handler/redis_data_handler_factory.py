from core.redis_data_handler.hash_handler import HashHandler
from core.redis_data_handler.list_handler import ListHandler
from core.redis_data_handler.redis_data_handler import TableHandler
from core.redis_data_handler.set_handler import SetHandler
from core.redis_data_handler.stream_handler import StreamHandler
from core.redis_data_handler.string_handler import StringHandler
from core.redis_data_handler.zset_handler import ZsetHandler


class UnsupportedTypeError(LookupError):
    def __init__(self, key_type: str):
        super().__init__(f"Redis type {key_type!r} is not supported")
        self.key_type = key_type


# Handlers are stateless, so one instance per type is shared.
_HANDLERS: dict[str, StringHandler | TableHandler] = {
    "string": StringHandler(),
    "list": ListHandler(),
    "hash": HashHandler(),
    "set": SetHandler(),
    "zset": ZsetHandler(),
    "stream": StreamHandler(),
}


def get_handler(key_type: str) -> StringHandler | TableHandler:
    try:
        return _HANDLERS[key_type]
    except KeyError:
        raise UnsupportedTypeError(key_type) from None
