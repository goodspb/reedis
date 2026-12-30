"""Turning raw Redis bytes into display text, without pretending the text is the value.

Display text is for humans only: anything written back to Redis must use the original bytes.
"""

import re

# Fonts have no glyph for these (macOS draws boxes); tabs and line ends show as what they are.
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def is_text(raw: bytes) -> bool:
    """True if ``raw`` is valid UTF-8, i.e. it survives a decode/encode round trip unchanged."""
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def to_display(raw) -> str:
    """UTF-8 text as-is, anything else as ``escape_binary`` shows it. Non-bytes values via str()."""
    if not isinstance(raw, bytes | bytearray):
        return str(raw)
    raw = bytes(raw)
    # Text keeps its control characters: it can be edited, and an escape would be saved as typed.
    return raw.decode("utf-8") if is_text(raw) else escape_binary(raw)


def escape_binary(raw: bytes) -> str:
    """``raw`` with undecodable bytes and control characters shown as ``\\xNN`` escapes."""
    return _CONTROL_CHARACTERS.sub(_escape, raw.decode("utf-8", errors="backslashreplace"))


def _escape(character: re.Match) -> str:
    return "".join(f"\\x{byte:02x}" for byte in character[0].encode())
