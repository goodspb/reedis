"""String values as readable text, whatever Django or django-redis did to store them."""

import json
import logging
import pprint
from dataclasses import dataclass

import msgpack

from core.codec import is_text, to_display
from core.decompress import MAX_DECOMPRESSED_BYTES, DecompressedTooLargeError, decompress
from core.django_session import unpack_session
from core.safe_pickle import BlockedPickleError, safe_loads

logger = logging.getLogger(__name__)

# Items of ui.contentTypeList; any other shows the stored bytes as they are.
VIEW_AUTO, VIEW_JSON, VIEW_PICKLE, VIEW_MSGPACK = "Auto", "JSON", "Pickle", "MessagePack"
DECODING_VIEWS = (VIEW_AUTO, VIEW_JSON, VIEW_PICKLE, VIEW_MSGPACK)

PICKLE_START, PICKLE_STOP = b"\x80", b"."  # protocol 2 and later; older ones look like text
JSON_STARTS = (b"{", b"[", b'"')  # a bare number or word reads the same as text


@dataclass(frozen=True)
class Rendered:
    text: str
    lossless: bool  # whether ``text`` may be saved back in place of the stored bytes
    encoding: str = ""  # what was decoded, e.g. "pickle + zlib"


def render_string(raw: bytes, view: str) -> Rendered:
    """``raw`` as text for the given view; as it is stored if the view can not decode it."""
    if view not in DECODING_VIEWS:
        return _plain(raw)
    try:
        data, compression = decompress(raw)
        shown = _decode(data, view) or _plain(data)
    except DecompressedTooLargeError as error:
        limit = MAX_DECOMPRESSED_BYTES // (1024 * 1024)
        notice = f"# Not decompressed: the {error.compression} value is larger than {limit} MB."
        return Rendered(f"{notice}\n\n{to_display(raw)}", False, error.compression)
    if not compression:
        return shown
    encoding = f"{shown.encoding} + {compression}" if shown.encoding else compression
    return Rendered(shown.text, False, encoding)  # saving would store it uncompressed


def _decode(data: bytes, view: str) -> Rendered | None:
    if view == VIEW_JSON:
        return _from_json(data)
    if view == VIEW_PICKLE:
        return _from_pickle(data)
    if view == VIEW_MSGPACK:
        return _from_msgpack(data)
    if data.startswith(PICKLE_START) and data.endswith(PICKLE_STOP):
        shown = _from_pickle(data)
        if shown is not None:
            return shown
    if is_text(data):
        return _from_json(data) if data.lstrip().startswith(JSON_STARTS) else _from_session(data)
    # django-redis stores integers as text: a binary one is some other value.
    return _from_msgpack(data, allow_int=False)


def _plain(data: bytes) -> Rendered:
    return Rendered(to_display(data), is_text(data))


def _from_session(data: bytes) -> Rendered | None:
    payload = unpack_session(data)
    if payload is None:
        return None
    shown = _from_pickle(payload) if payload.startswith(PICKLE_START) else _from_json(payload)
    # Saving would store it without the signature, and Django would drop the session.
    return shown and Rendered(shown.text, False, "Django session")


def _from_json(data: bytes) -> Rendered | None:
    if not is_text(data):
        return None
    try:
        text = json.dumps(json.loads(data), indent=4, ensure_ascii=False)
        text.encode()  # an escaped lone surrogate could not be saved back
    except ValueError, RecursionError:
        logger.info("value is not JSON that can be formatted")
        return None
    return Rendered(text, True, "JSON")


def _from_pickle(data: bytes) -> Rendered | None:
    # A representation of the object, not the value: never editable.
    try:
        return Rendered(pprint.pformat(safe_loads(data)), False, "pickle")
    except BlockedPickleError as error:
        notice = f"# Pickle not loaded: it references {error.global_name}, which Reedis does not load for safety."
        return Rendered(f"{notice}\n\n{to_display(data)}", False, "pickle")
    except Exception:  # a broken pickle can raise anything
        logger.info("value is not a pickle", exc_info=True)
        return None


def _from_msgpack(data: bytes, allow_int: bool = True) -> Rendered | None:
    try:
        value = msgpack.unpackb(data, raw=False, strict_map_key=False)
        if type(value) is int and not allow_int:
            return None
        return Rendered(pprint.pformat(value), False, "msgpack")
    except ValueError, TypeError, RecursionError:
        logger.info("value is not msgpack")
        return None
