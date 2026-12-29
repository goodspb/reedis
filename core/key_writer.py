"""Creating keys and adding members: the writes behind the add-key and add-member dialogs (Qt-free)."""

import json
from dataclasses import dataclass

from redis import Redis
from redis.exceptions import RedisClusterException, ResponseError

from core.codec import to_display

# What a new key starts with, per type (Redis has no empty collections).
_NEW_KEY_WRITERS = {
    "string": lambda r, name: r.set(name, "New String"),
    "list": lambda r, name: r.rpush(name, "New List"),
    "hash": lambda r, name: r.hset(name, "New Hash", "NewValue"),
    "set": lambda r, name: r.sadd(name, "New Set"),
    "zset": lambda r, name: r.zadd(name, {"New ZSet": 1.0}),
    "stream": lambda r, name: r.xadd(name, {"New Stream": "New Value"}),
}


DELETE_BATCH_SIZE = 500  # keys per DEL: one huge command would block the server for everyone


class CrossSlotError(Exception):
    """Redis Cluster refused a rename because the two names hash to different slots; nothing was changed."""

    def __init__(self, old: bytes, new: bytes):
        super().__init__(
            f"'{to_display(old)}' and '{to_display(new)}' are in different Redis Cluster slots, "
            "and a cluster can only rename a key within its own slot; nothing was changed.\n\n"
            "To keep keys in one slot, give them the same hash tag in braces, "
            "e.g. user:{42}:name and user:{42}:email."
        )


def _is_cross_slot(error: Exception) -> bool:
    message = str(error)
    # redis-py refuses before sending ("... all keys must map to the same key slot"); a server says CROSSSLOT.
    return "same key slot" in message or message.startswith("CROSSSLOT")


def rename_key(r: Redis, old: bytes, new: bytes) -> bool:
    """RENAMENX (RENAME would silently overwrite): False if ``new`` exists. CrossSlotError on a cluster."""
    try:
        return bool(r.renamenx(old, new))
    except (RedisClusterException, ResponseError) as error:
        if _is_cross_slot(error):
            raise CrossSlotError(old, new) from error
        raise


def delete_keys(r: Redis, keys: list[bytes]) -> int:
    """Delete ``keys`` and return how many still existed. If it fails, earlier batches stay deleted."""
    batches = (keys[i : i + DELETE_BATCH_SIZE] for i in range(0, len(keys), DELETE_BATCH_SIZE))
    return sum(r.delete(*batch) for batch in batches)  # on a cluster, redis-py splits each by slot


@dataclass(frozen=True)
class NewMember:
    """A member to add, as typed in the dialog; only the inputs the key's type uses are read."""

    value: str
    field: str = ""  # hash
    score: str = ""  # zset
    stream_id: str = "*"  # stream: "*" lets Redis pick the id


def create_key(r: Redis, name: str, key_type: str) -> None:
    writer = _NEW_KEY_WRITERS.get(key_type)
    if writer is None:
        raise ValueError(f"can not create keys of type {key_type}")
    writer(r, name)


def parse_stream_fields(text: str) -> dict[str, str]:
    """A stream entry's fields from a JSON object, or a JSON array (fields named 0, 1, …)."""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError("Value must be a JSON object.") from error
    if isinstance(parsed, list):
        parsed = {str(i): v for i, v in enumerate(parsed)}
    if not isinstance(parsed, dict) or not parsed:
        raise ValueError("Value must be a non-empty JSON object.")
    return {name: v if isinstance(v, str) else json.dumps(v) for name, v in parsed.items()}


def add_member(r: Redis, key: bytes | str, key_type: str, member: NewMember) -> None:
    match key_type:
        case "list":
            r.rpush(key, member.value)
        case "hash":
            r.hset(key, member.field, member.value)
        case "set":
            r.sadd(key, member.value)
        case "zset":
            r.zadd(key, {member.value: member.score})
        case "stream":
            r.xadd(key, parse_stream_fields(member.value), member.stream_id or "*")
        case _:
            raise ValueError(f"can not add members to a {key_type}")
