import logging
import sys

import pytest
from PySide6.QtCore import qWarning

from util import log_util


@pytest.fixture
def clean_logging(monkeypatch):
    """configure_logging changes process-wide state; put it all back afterwards."""
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    yield
    for handler in root.handlers:
        if handler not in handlers:
            handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)
    log_util.restore_qt_message_handler()


def _log_text(tmp_path) -> str:
    for handler in logging.getLogger().handlers:
        handler.flush()
    return (tmp_path / log_util.LOG_FILE_NAME).read_text(encoding="utf-8")


def test_writes_to_log_file_in_given_dir(clean_logging, tmp_path):
    log_util.configure_logging(log_dir=tmp_path, level_name=None)
    logging.getLogger("core.something").info("hello %s", "file")
    assert "core.something" in _log_text(tmp_path)
    assert "hello file" in _log_text(tmp_path)


def test_default_level_is_info(clean_logging, tmp_path):
    log_util.configure_logging(log_dir=tmp_path, level_name=None)
    logging.getLogger("x").debug("hidden")
    logging.getLogger("x").info("shown")
    text = _log_text(tmp_path)
    assert "shown" in text and "hidden" not in text


def test_level_from_name(clean_logging, tmp_path):
    log_util.configure_logging(log_dir=tmp_path, level_name="debug")
    logging.getLogger("x").debug("now shown")
    assert "now shown" in _log_text(tmp_path)


def test_unknown_level_falls_back_to_info_and_says_so(clean_logging, tmp_path):
    log_util.configure_logging(log_dir=tmp_path, level_name="chatty")
    assert logging.getLogger().level == logging.INFO
    assert "chatty" in _log_text(tmp_path)


def test_calling_twice_does_not_duplicate_lines(clean_logging, tmp_path):
    log_util.configure_logging(log_dir=tmp_path, level_name=None)
    log_util.configure_logging(log_dir=tmp_path, level_name=None)
    logging.getLogger("x").info("once")
    assert _log_text(tmp_path).count("once") == 1


def test_uncaught_exceptions_are_logged(clean_logging, tmp_path):
    log_util.configure_logging(log_dir=tmp_path, level_name=None)
    try:
        raise RuntimeError("kaboom")
    except RuntimeError:
        sys.excepthook(*sys.exc_info())
    text = _log_text(tmp_path)
    assert "uncaught exception" in text and "RuntimeError: kaboom" in text


def test_keyboard_interrupt_is_not_logged_as_a_crash(clean_logging, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(sys, "__excepthook__", lambda *a: calls.append(a[0]))
    log_util.configure_logging(log_dir=tmp_path, level_name=None)
    sys.excepthook(KeyboardInterrupt, KeyboardInterrupt(), None)
    assert calls == [KeyboardInterrupt]
    assert "uncaught exception" not in _log_text(tmp_path)


def test_qt_warnings_go_to_the_log(clean_logging, tmp_path):
    log_util.configure_logging(log_dir=tmp_path, level_name=None)
    qWarning("qt says hi")
    text = _log_text(tmp_path)
    assert "qt says hi" in text and " qt " in text


def test_log_dir_defaults_to_settings_dir(clean_logging, tmp_path, monkeypatch):
    monkeypatch.setenv("REEDIS_HOME", str(tmp_path))
    log_util.configure_logging()
    logging.getLogger("x").warning("default place")
    assert "default place" in (tmp_path / "logs" / log_util.LOG_FILE_NAME).read_text(encoding="utf-8")


def test_level_defaults_to_env(clean_logging, tmp_path, monkeypatch):
    monkeypatch.setenv(log_util.LOG_LEVEL_ENV, "WARNING")
    log_util.configure_logging(log_dir=tmp_path)
    assert logging.getLogger().level == logging.WARNING
