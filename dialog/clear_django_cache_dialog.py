from collections.abc import Callable

from PySide6.QtWidgets import QDialog, QMessageBox

from ui.ui_clear_django_cache import Ui_ClearDjangoCacheDialog

MAX_VERSION_LENGTH = 18  # more digits than any version has


class ClearDjangoCacheDialog(QDialog):
    """Asks which cache to clear; the caller confirms and deletes (``on_submit(prefix, version)``, None: every one)."""

    def __init__(self, on_submit: Callable[[str, int | None], None], prefix: str = "", version: str = "", parent=None):
        super().__init__(parent)
        self.ui = Ui_ClearDjangoCacheDialog()
        self.ui.setupUi(self)  # wires OK to accept()
        self.ui.prefixInput.setText(prefix)
        self.ui.versionInput.setText(version)
        self.on_submit = on_submit

    def accept(self) -> None:
        version = self.ui.versionInput.text().strip()
        if version and not (version.isascii() and version.isdigit() and len(version) <= MAX_VERSION_LENGTH):
            message = "Version must be a number, or empty for every version."
            QMessageBox.warning(self, "Error", message, QMessageBox.StandardButton.Ok)
            return  # stay open so the input can be fixed
        super().accept()  # closed first: the search ends with a question
        self.on_submit(self.ui.prefixInput.text(), int(version) if version else None)
