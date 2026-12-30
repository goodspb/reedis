"""Django sessions stored as strings, by session engines that save what ``SessionStore.encode()`` returns.

The samples were made by Django 6.1 and 3.2 (PickleSerializer, and the format from before Django 3.1).
"""

import base64
import json
import os
import pickle
import zlib

import pytest

from core import decompress as decompress_module
from core.value_format import Rendered, render_string
from tests.conftest import open_key

SMALL = {"_auth_user_id": "7", "name": "中文"}
BIG = {**SMALL, "cart": ["book"] * 20}

SIGNED = "eyJfYXV0aF91c2VyX2lkIjoiNyIsIm5hbWUiOiJcdTRlMmRcdTY1ODcifQ:1xiq8r:GFIk2th791jQYP7C9-FR6x06ZyohwYBBYOH7gbcwT2M"
SIGNED_COMPRESSED = (
    ".eJyrVopPLC3JiC8tTi2Kz0xRslIyV9JRykvMTQUyY0pNUo1SYkrNTC1AosmJRSVKVtFKSfn52UDuIKBiawEmpjqD"
    ":1xiq8r:kqim7febGImJcw9zBtWxbucR9rHsvdFkuVfBZyV6NEI"
)
SIGNED_PICKLE = (
    "gAWVKQAAAAAAAAB9lCiMDV9hdXRoX3VzZXJfaWSUjAE3lIwEbmFtZZSMBuS4reaWh5R1Lg"
    ":1xiq8t:xIBHAFytt722EwQerxEfh-pZP6gzDgN3jhwpA0NYymo"
)
LEGACY = (
    "NzhjYzc5YWVjYzI3NmVkMWQzYmFmODczOWRhNzYxNGMxZjA5ZjY5YTp7Il9hdXRoX3VzZXJfaWQiOiI3IiwibmFtZSI6Ilx1NGUyZFx1NjU4NyJ9"
)
LEGACY_PICKLE = (
    "ZTZiYzE0YmRhZDUyNDkxZjVjNGU5N2Q1NjRhNDNlY2RkMDU2OWZhODqABZUpAAAAAAAAAH2UKIwNX2F1dGhfdXNlcl9pZJSMATeUjARuYW1llIwG5Lit"
    "5paHlHUu"
)


def _json(value) -> str:
    return json.dumps(value, indent=4, ensure_ascii=False)


def _signed(payload: bytes) -> bytes:
    """``payload`` as Django signs it, compressed; the signature is not one Django would accept."""
    encoded = base64.urlsafe_b64encode(zlib.compress(payload)).rstrip(b"=")
    return b"." + encoded + b":1xiq8r:" + b"A" * 43


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        (SIGNED, _json(SMALL)),
        (SIGNED_COMPRESSED, _json(BIG)),
        (SIGNED_PICKLE, repr(SMALL)),
        (LEGACY, _json(SMALL)),
        (LEGACY_PICKLE, repr(SMALL)),
    ],
    ids=["signed", "signed-compressed", "signed-pickle", "legacy", "legacy-pickle"],
)
def test_auto_decodes_sessions(stored, shown):
    # Never editable: Django rejects a session whose signature does not match.
    assert render_string(stored.encode(), "Auto") == Rendered(shown, False, "Django session")


def test_session_in_a_compressed_value():
    raw = zlib.compress(SIGNED.encode())

    assert render_string(raw, "Auto") == Rendered(_json(SMALL), False, "Django session + zlib")


@pytest.mark.parametrize(
    "text",
    [
        SIGNED.rsplit(":", 1)[0],  # no signature
        SIGNED[:-1],
        SIGNED + "\n",
        SIGNED[1:],  # not JSON any more
        "." + SIGNED,  # says it is compressed, but is not
        SIGNED_COMPRESSED[1:],
        "WzEsMl0:1xiq8r:" + "A" * 43,  # [1,2]: signed, but no session
        "a:1xiq8r:" + "A" * 43,  # not base64
        LEGACY[:-1],
        LEGACY[4:],
        base64.b64encode(b"a" * 40 + b":hello").decode(),
        "deadbeef",
    ],
)
def test_other_text_is_left_alone(text):
    assert render_string(text.encode(), "Auto") == Rendered(text, True, "")


@pytest.mark.parametrize("view", ["Plain text", "JSON", "Pickle"])
def test_other_views_show_the_stored_session(view):
    assert render_string(SIGNED.encode(), view) == Rendered(SIGNED, True, "")


class _RunsCommand:
    def __init__(self, path):
        self.path = path

    def __reduce__(self):
        return (os.system, (f"touch {self.path}",))


def test_a_pickled_session_never_runs_code(tmp_path):
    marker = tmp_path / "pwned"
    shown = render_string(_signed(pickle.dumps({"x": _RunsCommand(marker)})), "Auto")

    assert "not loaded" in shown.text and "system" in shown.text
    assert not shown.lossless
    assert not marker.exists()


def test_a_session_stops_at_the_size_limit(monkeypatch):
    monkeypatch.setattr(decompress_module, "MAX_DECOMPRESSED_BYTES", 1000)
    raw = _signed(json.dumps({"x": "y" * 2000}).encode())

    shown = render_string(raw, "Auto")

    assert shown.text.startswith("# Not decompressed")
    assert raw.decode() in shown.text
    assert not shown.lossless


def test_window_shows_a_session_read_only(connected, fake_redis):
    fake_redis.set("k", SIGNED)
    connected.keys.refresh()

    open_key(connected, "k")

    assert connected.ui.contentStrEdit.toPlainText() == _json(SMALL)
    assert connected.ui.contentStrEdit.isReadOnly()
    assert "Django session" in connected.ui.sizeLabel.text()
    connected.content.save()  # the TTL only
    assert fake_redis.get("k") == SIGNED.encode()
