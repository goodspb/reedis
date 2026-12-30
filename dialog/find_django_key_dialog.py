from collections.abc import Callable

from PySide6.QtWidgets import QDialog, QMessageBox

from ui.ui_find_django_key import Ui_FindDjangoKeyDialog


class FindDjangoKeyDialog(QDialog):
    """Asks for the key name passed to ``cache.get()``; the caller looks it up (``on_submit(name)``)."""

    def __init__(self, on_submit: Callable[[str], None], parent=None):
        super().__init__(parent)
        self.ui = Ui_FindDjangoKeyDialog()
        self.ui.setupUi(self)  # wires OK to accept()
        self.on_submit = on_submit

    def accept(self) -> None:
        name = self.ui.keyNameInput.text()
        if not name:
            QMessageBox.warning(self, "Error", "Key name is required.", QMessageBox.StandardButton.Ok)
            return  # stay open so the input can be fixed
        super().accept()  # closed first: the search may end with a message
        self.on_submit(name)
