"""Turning raw Redis bytes into display text, without pretending the text is the value.

Display text is for humans only: anything written back to Redis must use the original bytes.
"""


def is_text(raw: bytes) -> bool:
    """True if ``raw`` is valid UTF-8, i.e. it survives a decode/encode round trip unchanged."""
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def to_display(raw) -> str:
    """UTF-8 text as-is; undecodable bytes shown as ``\\xNN`` escapes. Non-bytes values via str()."""
    if not isinstance(raw, bytes | bytearray):
        return str(raw)
    return bytes(raw).decode("utf-8", errors="backslashreplace")
