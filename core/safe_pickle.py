"""Unpickling that cannot run code.

``pickle.loads`` calls whatever callables the payload names (``os.system``, ``eval``, ...),
so a value written to Redis by someone else could execute code on this machine.
``safe_loads`` only resolves an explicit allowlist of plain data types.
"""

import io
import pickle

# (module, name) pairs a pickle may reference. Plain data only: nothing that calls,
# imports, opens or reaches attributes. Protocol 2+ encodes most builtins without globals.
ALLOWED_GLOBALS: frozenset[tuple[str, str]] = frozenset(
    {
        ("builtins", "set"),
        ("builtins", "frozenset"),
        ("builtins", "bytearray"),
        ("builtins", "complex"),
        ("builtins", "slice"),
        ("builtins", "range"),
        ("collections", "OrderedDict"),
        ("datetime", "date"),
        ("datetime", "time"),
        ("datetime", "datetime"),
        ("datetime", "timedelta"),
        ("datetime", "timezone"),
        ("decimal", "Decimal"),
        ("uuid", "UUID"),
        # Protocols 0-2 (pre-bytes-opcode) spell builtins as __builtin__ and encode bytes as
        # _codecs.encode(str, "latin1"): a pure data conversion.
        ("__builtin__", "set"),
        ("__builtin__", "frozenset"),
        ("__builtin__", "bytearray"),
        ("__builtin__", "complex"),
        ("_codecs", "encode"),
    }
)


class BlockedPickleError(pickle.UnpicklingError):
    """The pickle references a global outside ALLOWED_GLOBALS."""

    def __init__(self, global_name: str):
        super().__init__(f"pickle references {global_name}, which is not loaded for safety")
        self.global_name = global_name


class _RestrictedUnpickler(pickle.Unpickler):
    def find_class(self, module: str, name: str):
        if (module, name) not in ALLOWED_GLOBALS:
            raise BlockedPickleError(f"{module}.{name}")
        return super().find_class(module, name)


def safe_loads(data: bytes):
    """Like ``pickle.loads`` but raises BlockedPickleError for anything beyond plain data."""
    return _RestrictedUnpickler(io.BytesIO(data)).load()
