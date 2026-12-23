"""Logging for the app: stderr plus a rotating file in the settings dir, uncaught errors and Qt messages included.

The packaged app has no console, so the file (``~/.reedis/logs/reedis.log``) is where problems show up.
Set ``REEDIS_LOG_LEVEL`` (DEBUG, INFO, WARNING, ERROR) to change how much is written; INFO by default.
"""

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

from PySide6.QtCore import QMessageLogContext, QtMsgType, qInstallMessageHandler

from util.setting_util import get_user_setting_dir

LOG_LEVEL_ENV = "REEDIS_LOG_LEVEL"
LOG_DIR_NAME = "logs"
LOG_FILE_NAME = "reedis.log"
LOG_FILE_MAX_BYTES = 1024 * 1024
LOG_FILE_BACKUPS = 3
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s - %(message)s"
DEFAULT_LEVEL = logging.INFO

_QT_LEVELS = {
    QtMsgType.QtDebugMsg: logging.DEBUG,
    QtMsgType.QtInfoMsg: logging.INFO,
    QtMsgType.QtWarningMsg: logging.WARNING,
    QtMsgType.QtCriticalMsg: logging.ERROR,
    QtMsgType.QtFatalMsg: logging.CRITICAL,
}
_OWNED = "_reedis_handler"  # marks handlers added here, so a second call replaces them

logger = logging.getLogger(__name__)
qt_logger = logging.getLogger("qt")


def configure_logging(log_dir: str | Path | None = None, level_name: str | None = None) -> None:
    """Set up logging for the whole process; safe to call more than once."""
    log_dir = Path(log_dir) if log_dir is not None else Path(get_user_setting_dir()) / LOG_DIR_NAME
    log_dir.mkdir(parents=True, exist_ok=True)
    if level_name is None:
        level_name = os.environ.get(LOG_LEVEL_ENV)
    level = _parse_level(level_name)

    root = logging.getLogger()
    for handler in [h for h in root.handlers if getattr(h, _OWNED, False)]:
        root.removeHandler(handler)
        handler.close()
    formatter = logging.Formatter(LOG_FORMAT)
    file_handler = RotatingFileHandler(
        log_dir / LOG_FILE_NAME, maxBytes=LOG_FILE_MAX_BYTES, backupCount=LOG_FILE_BACKUPS, encoding="utf-8"
    )
    for handler in (logging.StreamHandler(sys.stderr), file_handler):
        handler.setFormatter(formatter)
        setattr(handler, _OWNED, True)
        root.addHandler(handler)
    root.setLevel(level if level is not None else DEFAULT_LEVEL)
    if level is None and level_name:
        logger.warning("unknown %s %r; using INFO", LOG_LEVEL_ENV, level_name)

    sys.excepthook = _log_uncaught
    qInstallMessageHandler(_log_qt_message)


def restore_qt_message_handler() -> None:
    qInstallMessageHandler(None)


def _parse_level(name: str | None) -> int | None:
    if not name:
        return None
    level = logging.getLevelName(name.strip().upper())
    return level if isinstance(level, int) else None


def _log_uncaught(exc_type: type[BaseException], exc: BaseException, traceback: TracebackType | None) -> None:
    # Also catches exceptions escaping Qt slots, which would otherwise only reach stderr.
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, traceback)
        return
    logger.critical("uncaught exception", exc_info=(exc_type, exc, traceback))


def _log_qt_message(mode: QtMsgType, context: QMessageLogContext, message: str) -> None:
    qt_logger.log(_QT_LEVELS.get(mode, logging.WARNING), message)
