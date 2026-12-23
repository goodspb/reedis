"""Status-bar messages and warning boxes shared by the main window's panels."""

import logging

from PySide6.QtWidgets import QMainWindow, QMessageBox

from core.codec import to_display
from core.content_loader import KeyNotFoundError
from core.redis_data_handler.redis_data_handler_factory import UnsupportedTypeError

logger = logging.getLogger(__name__)

# Errors whose message is meant for the user as is; anything else is reported as a Redis error.
EXPECTED_ERRORS = (KeyNotFoundError, UnsupportedTypeError)


def set_status(window: QMainWindow, message: str = "") -> None:
    if message:
        window.statusBar().showMessage(message)
    else:
        window.statusBar().clearMessage()


def warn(window: QMainWindow, message: str) -> None:
    QMessageBox.warning(window, "Error", message, QMessageBox.StandardButton.Ok)


def show_task_error(window: QMainWindow, error: BaseException) -> None:
    set_status(window)
    if isinstance(error, EXPECTED_ERRORS):
        warn(window, str(error))
        return
    logger.error("redis operation failed", exc_info=error)
    warn(window, f"Redis error: {error}")


def warn_name_taken(window: QMainWindow, name: bytes) -> None:
    warn(window, f"'{to_display(name)}' already exists; nothing was changed.")
