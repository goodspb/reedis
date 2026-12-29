"""Status-bar messages, warning boxes and background writes shared by the main window's panels."""

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import QMainWindow, QMessageBox

from core.codec import to_display
from core.content_loader import KeyNotFoundError
from core.key_writer import CrossSlotError
from core.read_only import ReadOnlyError
from core.redis_data_handler.redis_data_handler_factory import UnsupportedTypeError
from core.redis_handler import ConnectError
from window.task_runner import TaskRunner

logger = logging.getLogger(__name__)

# Errors whose message is meant for the user as is; anything else is reported as a Redis error.
EXPECTED_ERRORS = (KeyNotFoundError, UnsupportedTypeError, ConnectError, CrossSlotError, ReadOnlyError)
SAVING_MESSAGE = "Saving…"


def set_status(window: QMainWindow, message: str = "") -> None:
    if message:
        window.statusBar().showMessage(message)
    else:
        window.statusBar().clearMessage()


def warn(window: QMainWindow, message: str) -> None:
    QMessageBox.warning(window, "Error", message, QMessageBox.StandardButton.Ok)


def confirm(window: QMainWindow, message: str) -> bool:
    """Ask before something that can not be undone; pressing Return or Escape means no."""
    buttons = QMessageBox.StandardButton
    return QMessageBox.question(window, "Confirm", message, buttons.Yes | buttons.No, buttons.No) == buttons.Yes


def describe_error(error: BaseException) -> str:
    """What to tell the user about a failed task; errors we did not expect are logged as well."""
    if isinstance(error, EXPECTED_ERRORS):
        return str(error)
    logger.error("redis operation failed", exc_info=error)
    return f"Redis error: {error}"


def show_task_error(window: QMainWindow, error: BaseException) -> None:
    set_status(window)
    warn(window, describe_error(error))


def warn_name_taken(window: QMainWindow, name: bytes) -> None:
    warn(window, f"'{to_display(name)}' already exists; nothing was changed.")


def run_write(
    window: QMainWindow,
    tasks: TaskRunner,
    work: Callable[[], Any],
    on_success: Callable[[Any], None],
    on_error: Callable[[BaseException], None] | None = None,
) -> None:
    """Run a write in the background with a status message; errors are shown unless ``on_error`` takes them.

    No channel: a later write must not make an earlier one's result stale (each needs its follow-up).
    """

    def succeeded(result: Any) -> None:
        set_status(window)
        on_success(result)

    def failed(error: BaseException) -> None:
        set_status(window)
        if on_error is None:
            show_task_error(window, error)
        else:
            on_error(error)

    set_status(window, SAVING_MESSAGE)
    tasks.run(work, on_success=succeeded, on_error=failed)
