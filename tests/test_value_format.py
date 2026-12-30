"""String values shown decoded: what Django and django-redis serialized and compressed."""

import gzip
import json
import lzma
import os
import pickle
import zlib
from compression import zstd

import lz4.frame
import msgpack
import pytest

from core import decompress as decompress_module
from core.codec import to_display
from core.value_format import DECODING_VIEWS, VIEW_AUTO, Rendered, render_string
from tests.conftest import open_key

VALUE = {"name": "中文", "tags": ["a", "b"], "n": 1}
SHOWN_AS_PYTHON = "{'n': 1, 'name': '中文', 'tags': ['a', 'b']}"
SHOWN_AS_JSON = json.dumps(VALUE, indent=4, ensure_ascii=False)

# As django-redis calls them.
COMPRESSORS = {
    "zlib": lambda data: zlib.compress(data, 6),
    "gzip": gzip.compress,
    "lzma": lambda data: lzma.compress(data, preset=4),
    "lz4": lz4.frame.compress,
    "zstd": zstd.compress,
}
SERIALIZERS = {
    "pickle": (pickle.dumps, SHOWN_AS_PYTHON),
    "JSON": (lambda value: json.dumps(value).encode(), SHOWN_AS_JSON),
    "msgpack": (msgpack.dumps, SHOWN_AS_PYTHON),
}


@pytest.mark.parametrize("serializer", SERIALIZERS)
@pytest.mark.parametrize("compressor", COMPRESSORS)
def test_auto_decodes_compressed_values(serializer, compressor):
    dumps, shown = SERIALIZERS[serializer]
    raw = COMPRESSORS[compressor](dumps(VALUE))

    # Saving the text would store it uncompressed, so it is never editable.
    assert render_string(raw, "Auto") == Rendered(shown, False, f"{serializer} + {compressor}")


@pytest.mark.parametrize("serializer", SERIALIZERS)
def test_auto_decodes_uncompressed_values(serializer):
    dumps, shown = SERIALIZERS[serializer]

    assert render_string(dumps(VALUE), "Auto") == Rendered(shown, serializer == "JSON", serializer)


@pytest.mark.parametrize("protocol", range(2, pickle.HIGHEST_PROTOCOL + 1))
def test_auto_recognises_every_binary_pickle_protocol(protocol):
    assert render_string(pickle.dumps("hi", protocol), "Auto") == Rendered("'hi'", False, "pickle")


@pytest.mark.parametrize("value", [None, True, 1.5, "中文", b"\xff", [1, 2]])
def test_auto_decodes_small_msgpack_values(value):
    assert render_string(msgpack.dumps(value), "Auto") == Rendered(repr(value), False, "msgpack")


@pytest.mark.parametrize(
    "text", ["", "hello", "42", "-1", "1.50", "true", "x^y", "x^ is a zlib header", "{not json", "I1\n.", "中文"]
)
def test_auto_leaves_text_alone(text):
    assert render_string(text.encode(), "Auto") == Rendered(text, True, "")


def test_auto_unescapes_json_strings():
    assert render_string(b'"\\u4e2d"', "Auto") == Rendered('"中"', True, "JSON")


@pytest.mark.parametrize(
    "raw",
    [
        b"\xff\xfe",
        b"\xff",  # -1 in msgpack, but integers are never serialized
        b"\x80\x04 not a pickle\xff.",
        zlib.compress(b"x" * 100)[:-1],  # truncated
        zlib.compress(b"x" * 100) + b"\xff",
        lz4.frame.compress(b"\xff" * 100)[:-6],
        zstd.compress(b"x" * 100)[:-1],
        lzma.compress(b"x" * 100)[:-1],
        b"\x91" * 100_000,
    ],
)
def test_auto_shows_undecodable_values_raw(raw):
    assert render_string(raw, "Auto") == Rendered(to_display(raw), False, "")


@pytest.mark.parametrize("raw", [b"[" * 200_000, b'"\\ud800"'])  # too deep; not storable as UTF-8
@pytest.mark.parametrize("view", ["Auto", "JSON"])
def test_json_that_can_not_be_shown_formatted_stays_text(raw, view):
    assert render_string(raw, view) == Rendered(raw.decode(), True, "")


def test_auto_shows_compressed_text():
    assert render_string(zlib.compress(b"hello"), "Auto") == Rendered("hello", False, "zlib")


class _RunsCommand:
    def __init__(self, path):
        self.path = path

    def __reduce__(self):
        return (os.system, (f"touch {self.path}",))


def test_auto_never_runs_code(tmp_path):
    marker = tmp_path / "pwned"
    shown = render_string(zlib.compress(pickle.dumps(_RunsCommand(marker))), "Auto")

    assert "not loaded" in shown.text and "system" in shown.text
    assert not shown.lossless
    assert not marker.exists()


@pytest.mark.parametrize("compressor", COMPRESSORS)
def test_stops_at_the_size_limit(monkeypatch, compressor):
    monkeypatch.setattr(decompress_module, "MAX_DECOMPRESSED_BYTES", 1000)
    compress = COMPRESSORS[compressor]

    assert render_string(compress(b"x" * 1000), "Auto").text == "x" * 1000
    too_large = render_string(compress(b"x" * 1001), "Auto")
    assert too_large.text.startswith("# Not decompressed")
    assert not too_large.lossless


@pytest.mark.parametrize(("view", "serializer"), [("JSON", "JSON"), ("Pickle", "pickle"), ("MessagePack", "msgpack")])
def test_chosen_views_decompress_too(view, serializer):
    dumps, shown = SERIALIZERS[serializer]

    assert render_string(zlib.compress(dumps(VALUE)), view) == Rendered(shown, False, f"{serializer} + zlib")


def test_plain_text_view_shows_the_stored_bytes():
    raw = zlib.compress(b"hello")
    assert render_string(raw, "Plain text") == Rendered(to_display(raw), False, "")


def test_messagepack_view_shows_integers_too():
    """Auto does not: a single byte is more likely something else."""
    assert render_string(b"\xff", "MessagePack") == Rendered("-1", False, "msgpack")


def test_messagepack_view_falls_back_to_text():
    assert render_string(b"hello", "MessagePack") == Rendered("hello", True, "")


# --- in the window --------------------------------------------------------------------------


def _open(w, r, value) -> None:
    r.set("k", value)
    w.keys.refresh()
    open_key(w, "k")


def test_every_listed_view_is_known(connected):
    """An unknown name would silently show the stored bytes."""
    views = connected.ui.contentTypeList
    assert [views.itemText(i) for i in range(views.count())] == [VIEW_AUTO, "Plain text", *DECODING_VIEWS[1:]]


def test_opens_decoded_without_choosing_a_view(connected, fake_redis):
    raw = zlib.compress(pickle.dumps(VALUE))
    _open(connected, fake_redis, raw)

    assert connected.ui.contentTypeList.currentText() == "Auto"
    assert connected.ui.contentStrEdit.toPlainText() == SHOWN_AS_PYTHON
    assert connected.ui.contentStrEdit.isReadOnly()
    assert connected.ui.sizeLabel.text() == f"Size: {len(raw)} (pickle + zlib)"


@pytest.mark.parametrize("stored", [b'{"a":1.50,"a":2}', b"line\r\nline"])
def test_saving_only_the_ttl_keeps_the_stored_bytes(connected, fake_redis, stored):
    _open(connected, fake_redis, stored)
    connected.ui.ttlShowEditInput.setText("100")
    connected.content.save()

    assert fake_redis.get("k") == stored
    assert 0 < fake_redis.ttl("k") <= 100


def test_edits_are_saved_and_can_be_undone(connected, fake_redis):
    _open(connected, fake_redis, "old")
    for text in ("new", "old"):
        connected.ui.contentStrEdit.setPlainText(text)
        connected.content.save()
        assert fake_redis.get("k") == text.encode()
