"""Django sessions as ``SessionStore.encode()`` writes them, which some Redis session engines store as they are.

The ``cache`` and ``cached_db`` engines of Django store a plain dict instead, like any other cached value.
"""

import base64
import binascii
import re

from core.decompress import decompress

# django.core.signing.dumps(): [.]payload:timestamp:signature, "." if compressed. The signature is SHA-256 or SHA-1.
_SIGNED = re.compile(rb"(\.?)([A-Za-z0-9_-]+):[A-Za-z0-9]{1,8}:(?:[A-Za-z0-9_-]{43}|[A-Za-z0-9_-]{27})")
# Before Django 3.1: hash:payload, all of it in base64.
_LEGACY = re.compile(rb"[A-Za-z0-9+/]+={0,2}")
_LEGACY_HASH = re.compile(rb"[0-9a-f]{40}:")

_DICT_STARTS = (b"{", b"\x80")  # JSON; pickle, only of old projects


def unpack_session(data: bytes) -> bytes | None:
    """The serialized dict (JSON or pickle) in ``data`` if it is an encoded session, else None.

    The signature is not checked: that takes the project's SECRET_KEY. Raises DecompressedTooLargeError.
    """
    signed = _SIGNED.fullmatch(data)
    payload = _unpack_signed(signed[2], bool(signed[1])) if signed else _unpack_legacy(data)
    return payload if payload is not None and payload.startswith(_DICT_STARTS) else None


def _unpack_signed(encoded: bytes, compressed: bool) -> bytes | None:
    payload = _decode_base64(encoded + b"=" * (-len(encoded) % 4), altchars=b"-_")
    if payload is None or not compressed:
        return payload
    payload, compression = decompress(payload)
    return payload if compression == "zlib" else None


def _unpack_legacy(data: bytes) -> bytes | None:
    if not _LEGACY.fullmatch(data):
        return None
    decoded = _decode_base64(data)
    if decoded is None or not (found := _LEGACY_HASH.match(decoded)):
        return None
    return decoded[found.end() :]


def _decode_base64(encoded: bytes, altchars: bytes | None = None) -> bytes | None:
    try:
        return base64.b64decode(encoded, altchars=altchars, validate=True)
    except binascii.Error:
        return None
