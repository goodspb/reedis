"""Clearing the Django cache of one KEY_PREFIX, or of one version of it."""

import threading

import pytest
import redis
from PySide6.QtWidgets import QDialog, QMessageBox

from core import django_key, key_writer
from core.django_key import find_cache_keys
from dialog.clear_django_cache_dialog import ClearDjangoCacheDialog
from tests.conftest import key_index, key_list, open_key
from window import feedback, key_panel
from window.task_runner import TaskRunner

SESSION = ":1:django.contrib.sessions.cache"


@pytest.fixture(autouse=True)
def warnings(monkeypatch) -> list[str]:
    """What the user was warned about; a real message box would block the test."""
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: shown.append(args[2]))
    return shown


@pytest.fixture(autouse=True)
def questions(monkeypatch) -> list[str]:
    """The confirmations asked, all answered with yes."""
    asked = []
    monkeypatch.setattr(feedback, "confirm", lambda _window, message: asked.append(message) or True)
    return asked


def _load(w, r, *keys) -> None:
    r.mset(dict.fromkeys(keys, "v"))
    w.keys.refresh()


def _left(r) -> list[str]:
    return sorted(key.decode() for key in r.keys())


# --- in Redis -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("prefix", "version", "wanted"),
    [
        ("shop", 1, ["shop:1:a", "shop:1:user:7"]),
        ("shop", 2, ["shop:2:a"]),
        ("shop", None, ["shop:1:a", "shop:1:user:7", "shop:2:a"]),
        ("", 1, [":1:a", ":1:shop:1:a"]),
        ("", None, [":1234567:a", ":1:a", ":1:shop:1:a"]),
        ("s*p", None, ["s*p:1:a"]),
        ("a:7", 1, ["a:7:1:x"]),  # a KEY_PREFIX with a number in it, since the user named it
        ("sho", None, []),
        ("hop", 1, []),
        ("shop", 48213, ["shop:48213:mail"]),  # asked for
    ],
)
def test_finds_only_the_keys_of_the_prefix_and_version(fake_redis, prefix, version, wanted):
    keys = [
        *("shop:1:a", "shop:1:user:7", "shop:2:a", ":1:a", ":1:shop:1:a", ":1234567:a", "s*p:1:a", "a:7:1:x"),
        # not Django's, or not this prefix's
        *("shop", "shop:a", "shop:1", "shop:1x:a", "shop:01:a", "shop:48213:mail", "x:shop:1:a", "SHOP:1:a"),
        *("shopping:1:a", "shop:eu:1:a", "1:a", "stop:x:a"),
    ]
    fake_redis.mset(dict.fromkeys(keys, "v"))

    cursor, found = find_cache_keys(fake_redis, prefix.encode(), version)

    assert cursor == 0
    assert sorted(found) == sorted(key.encode() for key in wanted)


# --- in the window --------------------------------------------------------------------------


def test_clears_one_version_after_confirmation(connected, fake_redis, questions):
    _load(connected, fake_redis, "shop:1:a", "shop:1:b", "shop:2:a", "plain")
    connected.keys.clear_django_cache("shop", 1)

    assert _left(fake_redis) == ["plain", "shop:2:a"]
    assert sorted(key_list(connected)) == ["plain", "shop:2:a"]
    assert connected.statusBar().currentMessage() == "Deleted 2 keys"
    assert len(questions) == 1
    for part in ("2 keys", "KEY_PREFIX: shop", "Version: 1", "db0", "local", "shop:1:a", "shop:1:b"):
        assert part in questions[0]
    assert "Connection: local, db0\n" in questions[0]
    assert "session" not in questions[0]


def test_clears_every_version(connected, fake_redis, questions):
    _load(connected, fake_redis, ":1:a", ":2:a", "shop:1:a")
    connected.keys.clear_django_cache("", None)

    assert _left(fake_redis) == ["shop:1:a"]
    assert "KEY_PREFIX: (none)" in questions[0] and "Version: every version" in questions[0]


def test_declining_deletes_nothing(connected, fake_redis, monkeypatch):
    monkeypatch.setattr(feedback, "confirm", lambda *_: False)
    _load(connected, fake_redis, ":1:a", ":1:b")
    connected.keys.clear_django_cache("", 1)

    assert _left(fake_redis) == [":1:a", ":1:b"]
    assert sorted(key_list(connected)) == [":1:a", ":1:b"]


def test_asks_even_for_one_key(connected, fake_redis, questions):
    _load(connected, fake_redis, ":1:a")
    connected.keys.clear_django_cache("", 1)
    assert "1 key?" in questions[0]


def test_warns_that_sessions_are_among_the_keys(connected, fake_redis, questions):
    """Deleting them signs users out; cached_db sessions are read from the database again."""
    _load(connected, fake_redis, f"{SESSION}abc", f"{SESSION}def", f"{SESSION}d_dbghi", ":1:a")
    connected.keys.clear_django_cache("", 1)

    assert "2 sessions" in questions[0] and "signed out" in questions[0]


def test_warns_about_a_session_whatever_the_prefix(connected, fake_redis, questions):
    _load(connected, fake_redis, "a:7:1:django.contrib.sessions.cacheabc")
    connected.keys.clear_django_cache("a:7", 1)
    assert "1 session among them" in questions[0]


def test_nothing_to_clear(connected, fake_redis, warnings, questions):
    _load(connected, fake_redis, "shop:1:a")
    connected.keys.clear_django_cache("shop", 2)

    assert warnings == ["No Django cache keys in db0 with KEY_PREFIX: shop, Version: 2."]
    assert questions == []


def test_searches_every_page(connected, fake_redis, monkeypatch, questions):
    monkeypatch.setattr(django_key, "FIND_PAGE_SIZE", 10)
    _load(connected, fake_redis, *(f":1:k{i}" for i in range(300)), "plain")
    connected.keys.clear_django_cache("", 1)

    assert _left(fake_redis) == ["plain"]
    assert "300 keys" in questions[0] and "and 290 more" in questions[0]


def test_closes_the_open_key(connected, fake_redis):
    """Else Save would bring it back."""
    _load(connected, fake_redis, ":1:a")
    open_key(connected, ":1:a")
    connected.keys.clear_django_cache("", 1)
    assert connected.content.shown_key is None


def test_switching_db_while_searching_deletes_nothing(connected, fake_redis, monkeypatch, qtbot, questions):
    _load(connected, fake_redis, ":1:a")
    release = threading.Event()
    monkeypatch.setattr(key_panel, "find_cache_keys", lambda *args: release.wait(5) and find_cache_keys(*args))
    tasks = connected.workspace.tasks = TaskRunner(connected)
    connected.keys.clear_django_cache("", 1)
    connected.ui.dbList.activated.emit(1)
    release.set()
    qtbot.waitUntil(tasks.is_idle, timeout=5000)

    assert questions == []
    assert _left(fake_redis) == [":1:a"]


def test_a_failure_midway_reloads_the_list(connected, fake_redis, monkeypatch, warnings):
    monkeypatch.setattr(key_writer, "DELETE_BATCH_SIZE", 1)
    _load(connected, fake_redis, ":1:a", ":1:b")
    real_delete = fake_redis.delete
    deleted = []

    def delete(key):
        if deleted:
            raise redis.ConnectionError("gone")
        deleted.append(key.decode())
        return real_delete(key)

    monkeypatch.setattr(fake_redis, "delete", delete)
    connected.keys.clear_django_cache("", 1)

    assert warnings == ["Redis error: gone"]
    assert key_list(connected) == _left(fake_redis) == [key for key in (":1:a", ":1:b") if key not in deleted]


def test_read_only_connections_do_not_offer_it(connected, fake_redis, monkeypatch, questions):
    _load(connected, fake_redis, ":1:a")
    assert connected.ui.actionClearDjangoCache.isEnabled()
    connected.workspace.sessions[connected.workspace.connection_id].read_only = True
    connected.connections.db_changed.emit()

    assert not connected.ui.actionClearDjangoCache.isEnabled()
    connected.keys.clear_django_cache("", 1)
    assert questions == []
    assert _left(fake_redis) == [":1:a"]


def test_does_nothing_without_a_connection(window, warnings, questions):
    window.keys.clear_django_cache("", 1)
    window.ui.actionClearDjangoCache.trigger()  # would block on the dialog
    assert warnings == questions == []


# --- the dialog -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "prefix", "version"),
    [("shop:2:a", "shop", "2"), (":1:a", "", "1"), ("plain", "", ""), (b"\xff:1:a", "", "")],
)
def test_the_menu_starts_from_the_selected_key(connected, fake_redis, monkeypatch, key, prefix, version):
    _load(connected, fake_redis, key)
    connected.ui.keyList.setCurrentIndex(key_index(connected, key_list(connected)[0]))
    shown = []

    def look(dialog):
        shown.append((dialog.ui.prefixInput.text(), dialog.ui.versionInput.text()))

    monkeypatch.setattr(ClearDjangoCacheDialog, "exec", look)
    connected.ui.actionClearDjangoCache.trigger()
    assert shown == [(prefix, version)]


@pytest.mark.parametrize(("typed", "version"), [("", None), ("2", 2), (" 3 ", 3)])
def test_the_dialog_submits(qtbot, typed, version):
    submitted = []
    dialog = ClearDjangoCacheDialog(on_submit=lambda *args: submitted.append(args), prefix="shop")
    qtbot.addWidget(dialog)
    dialog.ui.versionInput.setText(typed)
    dialog.accept()
    assert submitted == [("shop", version)]


@pytest.mark.parametrize("typed", ["x", "-1", "1.5", "²", "1" * 5000])
def test_the_dialog_requires_a_number(qtbot, warnings, typed):
    submitted = []
    dialog = ClearDjangoCacheDialog(on_submit=lambda *args: submitted.append(args))
    qtbot.addWidget(dialog)
    dialog.ui.versionInput.setMaxLength(10_000)
    dialog.ui.versionInput.setText(typed)
    dialog.accept()

    assert warnings == ["Version must be a number, or empty for every version."]
    assert submitted == []
    assert dialog.result() != QDialog.DialogCode.Accepted
