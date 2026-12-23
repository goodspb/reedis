import sys

from PySide6.QtWidgets import QApplication

from util.log_util import configure_logging
from util.resource_util import app_icon
from window.main_window import MainWindow

if __name__ == "__main__":
    configure_logging()
    app = QApplication(sys.argv)
    app.setWindowIcon(app_icon())
    widget = MainWindow(app=app)
    widget.show()
    sys.exit(app.exec())
