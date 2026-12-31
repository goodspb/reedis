"""The main window: builds the UI and wires its panels together.

Each panel owns one area of the window; they share state through a Workspace and talk through Qt signals:
connections --db_changed--> keys (reload), content (close the open key);
keys --key_selected, key_renamed, keys_deleted--> content;
keys --counts_outdated--> connections (keys per db);
connections --cleared--> keys, content.
"""

from PySide6.QtWidgets import QApplication, QLabel, QMainWindow

from dialog.contact_dialog import ContactDialog
from ui.ui_main import Ui_MainWindow
from util.resource_util import app_icon
from window.connection_panel import ConnectionPanel
from window.content_panel import ContentPanel
from window.key_panel import KeyPanel
from window.task_runner import SHUTDOWN_WAIT_MS, TaskRunner
from window.workspace import Workspace

# The ui module is generated from ui/main.ui:
#     pyside6-uic ui/main.ui -o ui/ui_main.py


class MainWindow(QMainWindow):
    def __init__(self, parent=None, app: QApplication | None = None, tasks: TaskRunner | None = None):
        super().__init__(parent)
        self.app = app
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        self.setWindowIcon(app_icon())  # the .ui file's icon path only resolves from inside ui/
        self._align_header_rows()
        # Redis calls run on the task runner, off the UI thread.
        self.workspace = Workspace(tasks if tasks is not None else TaskRunner(self))

        self.connections = ConnectionPanel(self, self.ui, self.workspace)
        self.keys = KeyPanel(self, self.ui, self.workspace)
        self.content = ContentPanel(self, self.ui, self.workspace)

        # Permanent, on the right of the status bar, where messages do not cover it.
        self.read_only_label = QLabel("Read-only", self)
        self.statusBar().addPermanentWidget(self.read_only_label)
        self._apply_read_only()

        self.connections.db_changed.connect(self._apply_read_only)
        self.connections.cleared.connect(self._apply_read_only)
        self.connections.db_changed.connect(self.content.clear)
        self.connections.db_changed.connect(self.keys.search)
        self.connections.cleared.connect(self.keys.clear)
        self.connections.cleared.connect(self.content.clear)
        self.keys.key_selected.connect(self.content.show_key)
        self.keys.key_renamed.connect(self.content.key_renamed)
        self.keys.keys_deleted.connect(self.content.keys_deleted)
        self.keys.counts_outdated.connect(self.connections.refresh_key_counts)
        self.ui.actionContact.triggered.connect(self.show_contact)

        if app is not None:
            # Cmd+Q / app.quit() can end the event loop without a closeEvent.
            app.aboutToQuit.connect(self._on_app_quit)

    def _align_header_rows(self) -> None:
        """Give the rows above the key list and above the content one height, so what is below lines up.

        Measured, not set in the .ui file: how tall buttons and input fields are depends on the platform.
        """
        rows = (self.ui.keySearchRow, self.ui.infoRow, self.ui.contentStrRow, self.ui.contentTableRow)
        height = max(row.sizeHint().height() for row in rows)
        for row in rows:
            row.setFixedHeight(height)

    def _apply_read_only(self) -> None:
        """Offer writes only if the shown connection allows them (its client refuses them anyway)."""
        read_only = self.workspace.read_only
        self.read_only_label.setVisible(read_only)
        self.keys.set_read_only(read_only)
        self.content.set_read_only(read_only)

    def show_contact(self) -> None:
        ContactDialog(parent=self).exec()

    def shutdown(self, wait_ms: int) -> None:
        """Close every session and stop background work for good (safe to call twice).

        Connections still being opened are closed when they arrive, even with no event loop left.
        """
        self.workspace.close_all()
        self.workspace.tasks.shutdown(wait_ms=wait_ms)

    def _on_app_quit(self) -> None:
        # Brief wait: lets in-flight work finish cleanly without holding up the quit for long.
        self.shutdown(wait_ms=SHUTDOWN_WAIT_MS)

    def closeEvent(self, event):
        self.shutdown(wait_ms=0)  # closing the window must not wait on the network
        super().closeEvent(event)
