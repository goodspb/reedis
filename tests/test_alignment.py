"""The key list and the content next to it line up, whichever content page is shown."""

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from window.workspace import STACK_INFO, STACK_STRING, STACK_TABLE


@pytest.mark.parametrize(
    ("page", "content"),
    [(STACK_INFO, "infoTable"), (STACK_STRING, "contentStrEdit"), (STACK_TABLE, "contentTable")],
)
def test_content_starts_level_with_the_key_list(connected, page, content):
    ui = connected.ui
    connected.show()
    ui.stackedContents.setCurrentIndex(page)
    QApplication.processEvents()

    def top(widget) -> int:
        return widget.mapTo(connected, QPoint(0, 0)).y()

    def right(widget) -> int:
        return widget.mapTo(connected, QPoint(widget.width(), 0)).x()

    assert top(getattr(ui, content)) == top(ui.keyList)
    assert right(getattr(ui, content)) == right(ui.stackedContents)
