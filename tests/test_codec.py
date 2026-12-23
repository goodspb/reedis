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
