import pytest

from core.codec import is_text, to_display


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"hello", "hello"),
        ("中文".encode(), "中文"),
        (b"", ""),
        (b"\xff\xfe", "\\xff\\xfe"),
        (b"ab\xffcd", "ab\\xffcd"),
    ],
)
def test_to_display(raw, expected):
    assert to_display(raw) == expected


@pytest.mark.parametrize(("raw", "expected"), [(b"hello", True), ("é".encode(), True), (b"", True), (b"\xff", False)])
def test_is_text(raw, expected):
    assert is_text(raw) is expected


def test_to_display_accepts_non_bytes():
    # zset scores and similar arrive as numbers.
    assert to_display(1.5) == "1.5"


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        (b"\x00\x01\xff", "\\x00\\x01\\xff"),
        (b"\x1b\x7f\xc2\x80\xff", "\\x1b\\x7f\\xc2\\x80\\xff"),  # \xc2\x80: a control character of two bytes
        ("中\ta\r\nb".encode() + b"\xff", "中\ta\r\nb\\xff"),
    ],
)
def test_binary_shows_control_characters_as_escapes(raw, shown):
    assert to_display(raw) == shown


def test_text_keeps_its_control_characters():
    """Text can be edited and saved: an escape would be stored as typed."""
    assert to_display(b"a\x00\x1b[0m") == "a\x00\x1b[0m"
