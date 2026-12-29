"""The list of saved connections: a combo box whose popup has a search box on top."""

from PySide6.QtCore import QEvent, QModelIndex, QObject, QPoint, QSortFilterProxyModel, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFrame,
    QLineEdit,
    QListView,
    QVBoxLayout,
    QWidget,
)

MAX_VISIBLE_ROWS = 12
POPUP_MARGIN = 6
LIST_KEYS = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown)
PICK_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)


class ConnectionComboBox(QComboBox):
    """QComboBox can not search its popup, so this shows one of its own; the rest is a plain combo box.

    Not an editable combo box: with half a name typed there, Delete or Connect would act on the connection
    still selected, not on the one the text suggests.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.popup = QFrame(self, Qt.WindowType.Popup)
        self.popup.setFrameShape(QFrame.Shape.StyledPanel)
        # Clicking the combo box while the popup is open only closes it, instead of opening it again.
        self.popup.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)

        self.search = QLineEdit(self.popup)
        self.search.setPlaceholderText("Search")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.installEventFilter(self)

        self._filtered = QSortFilterProxyModel(self)
        self._filtered.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._filtered.setSourceModel(self.model())

        self.matches = QListView(self.popup)
        self.matches.setModel(self._filtered)
        self.matches.setFrameShape(QFrame.Shape.NoFrame)
        self.matches.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.matches.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.matches.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # typing always goes to the search box
        self.matches.setMouseTracking(True)
        self.matches.entered.connect(self.matches.setCurrentIndex)
        self.matches.clicked.connect(self._pick)

        layout = QVBoxLayout(self.popup)
        layout.setContentsMargins(POPUP_MARGIN, POPUP_MARGIN, POPUP_MARGIN, POPUP_MARGIN)
        layout.addWidget(self.search)
        layout.addWidget(self.matches)

    def showPopup(self) -> None:
        self.search.clear()
        self._place_popup()
        self.popup.show()
        self.search.setFocus()
        selected = self._filtered.mapFromSource(self.model().index(self.currentIndex(), 0))
        self.matches.setCurrentIndex(selected)
        self.matches.scrollTo(selected)

    def hidePopup(self) -> None:
        self.popup.hide()
        super().hidePopup()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Arrow keys and Return typed in the search box work on the list below it."""
        if watched is self.search and event.type() == QEvent.Type.KeyPress:
            if event.key() in LIST_KEYS:
                QApplication.sendEvent(self.matches, event)
                return True
            if event.key() in PICK_KEYS:
                self._pick(self.matches.currentIndex())
                return True
        return super().eventFilter(watched, event)

    def _filter(self, text: str) -> None:
        self._filtered.setFilterFixedString(text.strip())
        self.matches.setCurrentIndex(self._filtered.index(0, 0))  # what Return picks

    def _pick(self, match: QModelIndex) -> None:
        if not match.isValid():
            return
        row = self._filtered.mapToSource(match).row()
        self.hidePopup()
        self.setCurrentIndex(row)
        self.activated.emit(row)  # like the standard popup: also when the row did not change

    def _place_popup(self) -> None:
        """Below the combo box, or above it if there is no room; wide enough for the longest name."""
        rows = max(1, min(self.count(), MAX_VISIBLE_ROWS))
        row_height = max(self.matches.sizeHintForRow(0), self.fontMetrics().height())
        self.matches.setFixedHeight(rows * row_height + 2 * self.matches.frameWidth())
        scroll_bar = self.matches.verticalScrollBar().sizeHint().width()
        names = self.matches.sizeHintForColumn(0) + scroll_bar + 2 * POPUP_MARGIN
        screen = self.screen().availableGeometry()
        self.popup.setFixedWidth(min(max(self.width(), names), screen.width()))
        self.popup.adjustSize()

        size = self.popup.size()
        below = self.mapToGlobal(QPoint(0, self.height()))
        above = self.mapToGlobal(QPoint(0, 0)).y() - size.height()
        fits_below = below.y() + size.height() <= screen.bottom()
        x = max(screen.left(), min(below.x(), screen.right() - size.width()))
        self.popup.move(x, below.y() if fits_below else max(screen.top(), above))
