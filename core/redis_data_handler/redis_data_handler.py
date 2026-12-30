"""Per-type data access for the content panel. Pure data: no Qt, no window.

Handlers are stateless. Paging state (the cursor) is passed in and the next cursor returned,
so the caller decides where results go and the calls can run off the UI thread.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum, auto

from redis import Redis

from core.codec import is_text, to_display

DEFAULT_PAGE_SIZE = 100


class ContentKind(Enum):
    STRING = auto()
    TABLE = auto()


class NameTakenError(Exception):
    """A rename was refused because the target key/field/member already exists. Nothing was changed."""

    def __init__(self, name: bytes):
        super().__init__(f"{to_display(name)!r} already exists")
        self.name = name


@dataclass(frozen=True)
class Cell:
    """One table cell. ``value`` is the original bytes for keys/fields/members/values, else a plain value."""

    value: bytes | float | str
    editable: bool = True

    @classmethod
    def raw(cls, value: bytes, editable: bool = True) -> Cell:
        # Undecodable bytes can't be typed back losslessly, so they are never editable.
        return cls(value, editable and is_text(value))


@dataclass(frozen=True)
class Page:
    headers: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    next_cursor: int | None  # None: no more pages


@dataclass(frozen=True)
class StringValue:
    text: str
    editable: bool  # False when saving ``text`` back would not reproduce the stored bytes
    size: int  # bytes
    encoding: str = ""  # what was decoded to get ``text``, e.g. "pickle + zlib"


class TableHandler(ABC):
    """A Redis type shown as rows (list, hash, set, zset, stream)."""

    kind = ContentKind.TABLE
    supports_match = False  # SCAN-style MATCH filter
    supports_range = False  # min/max id range (streams)

    @abstractmethod
    def load_page(
        self,
        r: Redis,
        key: bytes,
        cursor: int,
        *,
        count: int = DEFAULT_PAGE_SIZE,
        match: str = "*",
        value_range: tuple[str, str] = ("-", "+"),
    ) -> Page:
        """Rows starting at ``cursor`` (0 for the first page)."""

    @abstractmethod
    def delete_row(self, r: Redis, key: bytes, row: int, values: tuple) -> None:
        """Delete the row at position ``row`` whose cell values (as loaded) are ``values``."""

    def edit_cell(self, r: Redis, key: bytes, row: int, column: int, text: str, old_row: tuple):
        """Write the text typed into a cell; ``old_row`` holds the row's values before the edit.

        Returns the value now stored (bytes, or a number for numeric columns).
        Raises NameTakenError, having changed nothing, when a rename targets an existing name.
        """
        raise NotImplementedError(f"{type(self).__name__} cells are read-only")


def typed_bytes(text: str) -> bytes:
    """Bytes for text the user typed (edits are only offered on UTF-8 cells)."""
    return str(text).encode("utf-8")
