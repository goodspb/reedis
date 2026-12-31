"""The selected row changes colour as a whole when renaming ends by clicking elsewhere."""

from PySide6.QtCore import QEvent, QObject, QRect
from PySide6.QtWidgets import QAbstractItemView

from tests.conftest import key_index


class _PaintedAreas(QObject):
    def __init__(self):
        super().__init__()
        self.areas: list[QRect] = []

    def eventFilter(self, _watched, event) -> bool:
        if event.type() == QEvent.Type.Paint:
            self.areas.append(event.rect())
        return False


def test_leaving_the_rename_editor_repaints_the_whole_row(connected, fake_redis, qtbot):
    """Qt repaints only what the editor covered: the rest kept the colour of a focused list."""
    fake_redis.set("shop:1:a", "v")
    connected.keys.search()
    connected.ui.expandAllButton.click()
    with qtbot.waitActive(connected):
        connected.show()
        connected.activateWindow()
    view = connected.ui.keyList
    index = key_index(connected, "shop:1:a")
    view.setCurrentIndex(index)
    view.edit(index)
    assert view.state() == QAbstractItemView.State.EditingState
    qtbot.wait(50)  # until opening it is painted

    painted = _PaintedAreas()
    view.viewport().installEventFilter(painted)
    connected.ui.connectionList.setFocus()
    qtbot.waitUntil(lambda: view.state() != QAbstractItemView.State.EditingState)
    qtbot.wait(50)

    row = view.visualRect(index)
    assert any(area.contains(QRect(0, row.top(), row.right(), row.height())) for area in painted.areas)
