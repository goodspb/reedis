from collections.abc import Callable

from PySide6.QtWidgets import QDialog, QMessageBox

from ui.ui_add_key import Ui_AddKeyDialog


class AddKeyDialog(QDialog):
    """Asks for a new key's name and type; the caller writes it (``on_submit(name, key_type)``)."""

    def __init__(self, on_submit: Callable[[str, str], None], parent=None):
        super().__init__(parent)
        self.ui = Ui_AddKeyDialog()
        self.ui.setupUi(self)  # wires OK to accept()
        self.on_submit = on_submit

    def accept(self) -> None:
        name = self.ui.keyNameInput.text()
        if not name:
            QMessageBox.warning(self, "Error", "Key name is required.", QMessageBox.StandardButton.Ok)
            return  # stay open so the input can be fixed
        self.on_submit(name, self.ui.keyTypeList.currentText())
        super().accept()
