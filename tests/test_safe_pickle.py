import datetime
import decimal
import os
import pickle
import uuid
from collections import OrderedDict

import pytest

from core.safe_pickle import BlockedPickleError, safe_loads


@pytest.mark.parametrize(
    "value",
    [
        {"a": 1, "b": [1, 2.5, None, True], "c": ("t",), "d": {1, 2}, "e": frozenset({3})},
        "中文",
        b"\x00\xff",
        bytearray(b"ab"),
        complex(1, 2),
        datetime.datetime(2026, 12, 23, 10, 0, tzinfo=datetime.UTC),
        datetime.date(2026, 1, 1),
        datetime.time(12, 30),
        datetime.timedelta(days=2),
        decimal.Decimal("1.10"),
        uuid.UUID("12345678-1234-5678-1234-567812345678"),
        OrderedDict(a=1),
    ],
)
@pytest.mark.parametrize("protocol", [0, 2, pickle.HIGHEST_PROTOCOL])
def test_plain_data_round_trips(value, protocol):
    if protocol == 0 and isinstance(value, uuid.UUID):
        pytest.skip("protocol 0 needs copy_reg._reconstructor, deliberately not allowed")
    assert safe_loads(pickle.dumps(value, protocol=protocol)) == value


def test_protocol_0_object_reconstruction_is_blocked():
    with pytest.raises(BlockedPickleError, match="_reconstructor"):
        safe_loads(pickle.dumps(uuid.UUID(int=1), protocol=0))


class _RunsCommand:
    def __init__(self, path):
        self.path = path

    def __reduce__(self):
        return (os.system, (f"touch {self.path}",))


def test_code_execution_payload_is_blocked(tmp_path):
    marker = tmp_path / "pwned"
    payload = pickle.dumps(_RunsCommand(marker))

    with pytest.raises(BlockedPickleError, match="system"):
        safe_loads(payload)

    assert not marker.exists()


@pytest.mark.parametrize("name", ["eval", "exec", "getattr", "__import__", "open"])
def test_dangerous_builtins_are_blocked(name):
    payload = b"cbuiltins\n" + name.encode() + b"\n."
    with pytest.raises(BlockedPickleError):
        safe_loads(payload)


def test_unknown_class_reports_its_name():
    payload = b"cdjango.db.models.base\nmodel_unpickle\n."
    with pytest.raises(BlockedPickleError, match="django.db.models.base.model_unpickle") as info:
        safe_loads(payload)
    assert info.value.global_name == "django.db.models.base.model_unpickle"


def test_garbage_raises_regular_unpickling_error():
    with pytest.raises(pickle.UnpicklingError):
        safe_loads(b"not a pickle")
