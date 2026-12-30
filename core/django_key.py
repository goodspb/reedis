"""Django cache keys: ``KEY_PREFIX:version:key``, as Django's default KEY_FUNCTION builds them."""

import re
from dataclasses import dataclass

from core.redis_handler import KeyCursor, get_keys

_GLOB_CHARACTERS = re.compile(rb"([*?\[\]\\])")
_NUMBER = re.compile(rb":([0-9]+):")
# A longer number after a name is more likely an id (user:48213:mail) than a version.
MAX_VERSION_DIGITS = 3
# With no KEY_PREFIX the key starts with ":", which hardly anything but Django does.
MAX_VERSION_DIGITS_NO_PREFIX = 18

# Keys Redis looks at per call: many, as few of them match, yet not so many that other clients have to wait.
FIND_PAGE_SIZE = 1000


@dataclass(frozen=True)
class DjangoKey:
    prefix: bytes  # KEY_PREFIX, b"" if not set
    version: int
    name: bytes  # what the code passes to cache.get()


def parse_django_key(key: bytes) -> DjangoKey | None:
    """The parts of ``key`` if it looks like a Django cache key, else None.

    A guess from the name alone: another app's ``user:1:mail`` looks the same. The first number is taken as
    the version, since names contain numbers more often than a KEY_PREFIX does.
    """
    number = _NUMBER.search(key)
    if number is None:
        return None
    prefix, digits, name = key[: number.start()], number[1], key[number.end() :]
    max_digits = MAX_VERSION_DIGITS if prefix else MAX_VERSION_DIGITS_NO_PREFIX
    if not name or len(digits) > max_digits or (digits.startswith(b"0") and digits != b"0"):
        return None
    return DjangoKey(prefix, int(digits), name)


def find_django_keys(r, name: bytes, cursor: KeyCursor = 0) -> tuple[KeyCursor, list[bytes]]:
    """One page of the cache keys the code calls ``name``, whatever their KEY_PREFIX and version."""
    pattern = b"*:[0-9]*:" + _GLOB_CHARACTERS.sub(rb"\\\1", name)
    cursor, keys = get_keys(r, cursor, pattern, FIND_PAGE_SIZE)
    # The pattern also matches :1:user:2:name when looking for "name".
    return cursor, [key for key in keys if (parsed := parse_django_key(key)) and parsed.name == name]
