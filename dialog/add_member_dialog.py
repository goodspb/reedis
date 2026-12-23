from collections.abc import Callable

from PySide6.QtWidgets import QDialog, QLayout, QMessageBox

from core.key_writer import NewMember, parse_stream_fields
from ui.ui_add_member import Ui_AddMemberDialog

# Which optional inputs each type uses (the value input is always shown).
_INPUTS_BY_TYPE = {
    "list": set(),
    "hash": {"field"},
    "set": set(),
    "zset": {"score"},
    "stream": {"id"},
}


class AddMemberDialog(QDialog):
    """Asks for a member of a ``key_type`` key; the caller writes it (``on_submit(NewMember)``)."""

    def __init__(self, key_type: str, on_submit: Callable[[NewMember], None], parent=None):
        super().__init__(parent)
        self.ui = Ui_AddMemberDialog()
        self.ui.setupUi(self)  # wires OK to accept()
        self.key_type = key_type
        self.on_submit = on_submit
        used = _INPUTS_BY_TYPE.get(key_type, set())
        for name, layout in (("field", self.ui.fieldLayout), ("score", self.ui.scoreLayout), ("id", self.ui.idLayout)):
            if name not in used:
                _hide(layout)

    def accept(self) -> None:
        member = NewMember(
            value=self.ui.ValueTextEdit.toPlainText(),
            field=self.ui.FieldInput.text(),
            score=self.ui.ScoreInput.text(),
            stream_id=self.ui.IdInput.text(),
        )
        if self.key_type == "stream":
            try:
                parse_stream_fields(member.value)
            except ValueError as error:
                QMessageBox.warning(self, "Error", str(error), QMessageBox.StandardButton.Ok)
                return  # stay open so the input can be fixed
        self.on_submit(member)
        super().accept()


def _hide(layout: QLayout) -> None:
    for i in range(layout.count()):
        layout.itemAt(i).widget().hide()
