"""Django cache keys: recognised by name, and shown under the name the code uses."""

import pytest

from core.django_key import DjangoKey, parse_django_key
from tests.conftest import open_key


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b":1:greeting", DjangoKey(b"", 1, b"greeting")),  # no KEY_PREFIX: Django's default
        (b"shop:1:greeting", DjangoKey(b"shop", 1, b"greeting")),
        (b"shop:eu:2:greeting", DjangoKey(b"shop:eu", 2, b"greeting")),  # ":" in KEY_PREFIX
        (b":1:user:2:name", DjangoKey(b"", 1, b"user:2:name")),  # ":" and numbers in the name
        (b"shop:1::odd:", DjangoKey(b"shop", 1, b":odd:")),
        (b":20261229:greeting", DjangoKey(b"", 20261229, b"greeting")),  # the leading ":" is telling enough
        (b"\xff:1:\xfe", DjangoKey(b"\xff", 1, b"\xfe")),
    ],
)
def test_parses_django_keys(raw, expected):
    assert parse_django_key(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"plain",
        b"user:42",
        b":1:",
        b":1",
        b"1:greeting",
        b"user:name:mail",
        b"user:48213:mail",  # an id, not a version
        b"user:48213:1:mail",
        b"shop:01:greeting",  # Django writes the version as a plain number
        b"shop:-1:greeting",
        "shop:²:greeting".encode(),
        b":" + b"9" * 5000 + b":greeting",  # longer than int() accepts
    ],
)
def test_leaves_other_keys_alone(raw):
    assert parse_django_key(raw) is None


def _shown_name(w) -> str | None:
    edit = w.ui.djangoKeyEdit
    assert edit.isHidden() == w.ui.djangoKeyLabel.isHidden()
    return None if edit.isHidden() else edit.text()


def _open(w, r, key: str) -> None:
    r.set(key, "v")
    w.keys.refresh()
    open_key(w, key)


def test_shows_the_name_the_code_uses(connected, fake_redis):
    _open(connected, fake_redis, "shop:2:user:7:name")

    assert _shown_name(connected) == "user:7:name"
    assert connected.ui.djangoKeyEdit.isReadOnly()
    assert connected.ui.djangoKeyEdit.toolTip() == "KEY_PREFIX: shop\nVersion: 2"


def test_tells_that_there_is_no_prefix(connected, fake_redis):
    _open(connected, fake_redis, ":1:greeting")

    assert connected.ui.djangoKeyEdit.toolTip() == "KEY_PREFIX: (none)\nVersion: 1"


def test_shows_no_name_for_other_keys(connected, fake_redis):
    assert _shown_name(connected) is None
    _open(connected, fake_redis, ":1:greeting")
    _open(connected, fake_redis, "plain")

    assert _shown_name(connected) is None


def test_long_names_do_not_widen_the_window(connected, fake_redis):
    _open(connected, fake_redis, "plain")
    width = connected.minimumSizeHint().width()
    _open(connected, fake_redis, ":1:" + "x" * 1000)

    assert connected.minimumSizeHint().width() < width + 300
    assert connected.ui.djangoKeyEdit.cursorPosition() == 0  # the start of the name is in view
