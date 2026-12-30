"""Undoing the compressors of django-redis, recognised by the bytes each format starts with."""

import lzma
import zlib
from collections.abc import Callable
from compression import zstd
from dataclasses import dataclass

import lz4.frame

# A few KB can decompress to many GB; showing that would freeze or kill the app.
MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024
LZMA_MEMORY_LIMIT = 256 * 1024 * 1024  # an xz header can ask for a 4 GB dictionary


class DecompressedTooLargeError(ValueError):
    """The value decompresses to more than MAX_DECOMPRESSED_BYTES."""

    def __init__(self, compression: str):
        super().__init__(f"{compression} value is larger than {MAX_DECOMPRESSED_BYTES} bytes")
        self.compression = compression


@dataclass(frozen=True)
class _Format:
    name: str
    magic: bytes
    new_decompressor: Callable  # its decompress(data, max_length), eof and unused_data are used
    errors: tuple[type[Exception], ...]


_FORMATS = (
    _Format("gzip", b"\x1f\x8b", lambda: zlib.decompressobj(wbits=16 + zlib.MAX_WBITS), (zlib.error,)),
    _Format(
        "lzma",
        b"\xfd7zXZ\x00",
        lambda: lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=LZMA_MEMORY_LIMIT),
        (lzma.LZMAError,),
    ),
    _Format("lz4", b"\x04\x22\x4d\x18", lz4.frame.LZ4FrameDecompressor, (RuntimeError,)),
    _Format("zstd", b"\x28\xb5\x2f\xfd", zstd.ZstdDecompressor, (zstd.ZstdError,)),
    # Also how text starting with "x" can begin; its checksum then does not match.
    _Format("zlib", b"\x78", zlib.decompressobj, (zlib.error,)),
)


def decompress(raw: bytes) -> tuple[bytes, str]:
    """The decompressed value and its format's name; ``raw`` itself and "" if it is not compressed.

    Only complete values count. Raises DecompressedTooLargeError.
    """
    for candidate in _FORMATS:
        if raw.startswith(candidate.magic):
            data = _decompress_as(candidate, raw)
            return (raw, "") if data is None else (data, candidate.name)
    return raw, ""


def _decompress_as(candidate: _Format, raw: bytes) -> bytes | None:
    decompressor = candidate.new_decompressor()
    try:
        data = decompressor.decompress(raw, MAX_DECOMPRESSED_BYTES + 1)
    except candidate.errors:
        return None
    if len(data) > MAX_DECOMPRESSED_BYTES:
        raise DecompressedTooLargeError(candidate.name)
    return data if decompressor.eof and not decompressor.unused_data else None
