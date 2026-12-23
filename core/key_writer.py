"""Creating keys and adding members: the writes behind the add-key and add-member dialogs (Qt-free)."""

import json
from dataclasses import dataclass

from redis import Redis

# What a new key starts with, per type (Redis has no empty collections).
_NEW_KEY_WRITERS = {
    "string": lambda r, name: r.set(name, "New String"),
    "list": lambda r, name: r.rpush(name, "New List"),
    "hash": lambda r, name: r.hset(name, "New Hash", "NewValue"),
    "set": lambda r, name: r.sadd(name, "New Set"),
    "zset": lambda r, name: r.zadd(name, {"New ZSet": 1.0}),
    "stream": lambda r, name: r.xadd(name, {"New Stream": "New Value"}),
}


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
