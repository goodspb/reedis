import logging
import sys
from collections.abc import Callable
from functools import partial
from typing import Any

from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QLineEdit, QMessageBox, QWidget

from core.database_handler import Connection, add_or_edit_connections, get_connection
from ui.ui_add_or_edit_connection import Ui_AddOrEditConnectionDialog

logger = logging.getLogger(__name__)

MAX_PORT = 65535
TESTING_MESSAGE = "Testing…"
CLONE_SUFFIX = " (copy)"

# Tries a connection in the background, then passes the outcome as text to the callback.
OnTest = Callable[[Connection, Callable[[str], None]], None]


class AddOrEditConnectionDialog(QDialog):
    def __init__(
        self, connection_id=None, connection_index=0, parent=None, on_test: OnTest | None = None, clone: bool = False
    ):
        """Edit ``connection_id``, or add a connection: a blank one, or with ``clone`` a copy of ``connection_id``."""
        super().__init__(parent)
        self.ui = Ui_AddOrEditConnectionDialog()
        self.ui.setupUi(self)
        self.ui.buttonBox.accepted.connect(self.save_connection_clicked)
        self.show_widget_number = 0
        self._show_line()
        self._show_or_hide_layout(self.ui.sshWidget)
        self._show_or_hide_layout(self.ui.sslWidget)
        self._show_or_hide_layout(self.ui.sentinelWidget)
        self.ui.sshCheckBox.stateChanged.connect(self.ssh_checked)
        self.ui.sslCheckBox.stateChanged.connect(self.ssl_checked)
        self.ui.sentinelCheckBox.stateChanged.connect(self.sentinel_checked)
        self.ui.sshPrivateKeyToolButton.clicked.connect(self.ssh_private_key_clicked)
        self.ui.sslPublicKeylToolButton.clicked.connect(self.ssl_public_key_clicked)
        self.ui.sslPrivateKeyToolButton.clicked.connect(self.ssl_private_key_clicked)
        self.ui.sslAuthorityToolButton.clicked.connect(self.ssl_authority_clicked)
        self.current_connection = get_connection(connection_id)
        self._init_data()
        if clone and self.current_connection:
            self.ui.connectionNameEdit.setText(self.ui.connectionNameEdit.text() + CLONE_SUFFIX)
            self.current_connection = None  # saving adds a new one
        self.connection_index = connection_index
        self._on_test = on_test
        self._test_id = 0  # changes whenever a running test's result stops being of interest
        self.ui.testButton.setVisible(on_test is not None)
        self.ui.testButton.clicked.connect(self.test_clicked)
        for edit in self.findChildren(QLineEdit):
            edit.textChanged.connect(self._reset_test)
        for box in self.findChildren(QCheckBox):
            box.toggled.connect(self._reset_test)

    def _init_data(self):
        if not self.current_connection:
            return
        current_connection = self.current_connection
        self.ui.hostEdit.setText(current_connection.host)
        self.ui.portEdit.setText(str(current_connection.port))
        self.ui.usernameEdit.setText(current_connection.username)
        self.ui.passwordEdit.setText(current_connection.password)
        self.ui.sshCheckBox.setChecked(current_connection.ssh)
        self.ui.sslCheckBox.setChecked(current_connection.ssl)
        self.ui.sentinelCheckBox.setChecked(current_connection.sentinel)
        self.ui.clusterCheckBox.setChecked(current_connection.cluster)
        self.ui.readonlyCheckBox.setChecked(current_connection.readonly)

        self.ui.sshHostEdit.setText(current_connection.ssh_host)
        self.ui.sshPortEdit.setText(current_connection.ssh_port)
        self.ui.sshUsernameEdit.setText(current_connection.ssh_username)
        self.ui.sshPasswordEdit.setText(current_connection.ssh_password)
        self.ui.sshPrivateKeyLineEdit.setText(current_connection.ssh_private_key)
        self.ui.sshPassphraseEdit.setText(current_connection.ssh_passphrase)
        self.ui.sshTimeoutEdit.setText(str(current_connection.ssh_timeout))

        self.ui.sslPublicKeylLineEdit.setText(current_connection.ssl_public_key)
        self.ui.sslPrivateKeylineEdit.setText(current_connection.ssl_private_key)
        self.ui.sslAuthorityLineEdit.setText(current_connection.ssl_authority)

        self.ui.sentinelMasterGroupNameEdit.setText(current_connection.sentinel_master_group_name)
        self.ui.sentinelRedisNodePasswordEdit.setText(current_connection.sentinel_redis_node_password)
        # add connection name
        self.ui.connectionNameEdit.setText(
            current_connection.host + ":" + str(current_connection.port)
            if not current_connection.name
            else current_connection.name
        )

    def _show_or_hide_layout(self, w: QWidget, hide=True):
        if hide:
            w.hide()
            self.show_widget_number = max(self.show_widget_number - 1, 0)
            return
        w.show()
        self.show_widget_number = self.show_widget_number + 1

    def _show_line(self):
        self.ui.line.show() if self.show_widget_number > 0 else self.ui.line.hide()

    def ssh_checked(self, v):
        # v == 2 means: checked
        self._show_or_hide_layout(self.ui.sshWidget, v != 2)
        self._show_line()

    def ssl_checked(self, v):
        self._show_or_hide_layout(self.ui.sslWidget, v != 2)
        self._show_line()

    def sentinel_checked(self, v):
        self._show_or_hide_layout(self.ui.sentinelWidget, v != 2)
        self._show_line()

    def _whole_number(self, edit: QLineEdit, name: str, hint: str, maximum: int | None = None) -> int | None:
        """The number typed in ``edit``, or None (after warning the user) if it is not one from 1 to ``maximum``."""
        text = edit.text().strip()
        if text.isdecimal() and int(text) > 0 and (maximum is None or int(text) <= maximum):
            return int(text)
        QMessageBox.warning(self, "Error", f"{name} must be {hint}.")
        return None

    def _read_form(self) -> dict[str, Any] | None:
        """The Connection fields as typed, or None (after warning the user) if something is invalid."""
        ui = self.ui
        port_hint = f"a whole number from 1 to {MAX_PORT}"
        port = self._whole_number(ui.portEdit, "Port", port_hint, MAX_PORT)
        if port is None:
            return None
        if ui.sshCheckBox.isChecked() and self._whole_number(ui.sshPortEdit, "SSH port", port_hint, MAX_PORT) is None:
            return None
        ssh_timeout = self._whole_number(ui.sshTimeoutEdit, "SSH timeout", "a whole number of seconds (1 or more)")
        if ssh_timeout is None:
            return None
        return {
            "name": ui.connectionNameEdit.text() or f"{ui.hostEdit.text()}:{port}",
            "host": ui.hostEdit.text(),
            "port": port,
            "username": ui.usernameEdit.text(),
            "password": ui.passwordEdit.text(),
            "ssh": ui.sshCheckBox.isChecked(),
            "ssl": ui.sslCheckBox.isChecked(),
            "sentinel": ui.sentinelCheckBox.isChecked(),
            "cluster": ui.clusterCheckBox.isChecked(),
            "readonly": ui.readonlyCheckBox.isChecked(),
            "ssh_host": ui.sshHostEdit.text(),
            "ssh_port": ui.sshPortEdit.text(),
            "ssh_username": ui.sshUsernameEdit.text(),
            "ssh_password": ui.sshPasswordEdit.text(),
            "ssh_private_key": ui.sshPrivateKeyLineEdit.text(),
            "ssh_passphrase": ui.sshPassphraseEdit.text(),
            "ssh_timeout": ssh_timeout,
            "ssl_public_key": ui.sslPublicKeylLineEdit.text(),
            "ssl_private_key": ui.sslPrivateKeylineEdit.text(),
            "ssl_authority": ui.sslAuthorityLineEdit.text(),
            "sentinel_master_group_name": ui.sentinelMasterGroupNameEdit.text(),
            "sentinel_redis_node_password": ui.sentinelRedisNodePasswordEdit.text(),
        }

    def test_clicked(self) -> None:
        values = self._read_form()
        if values is None:
            return
        self._reset_test()
        self.ui.testButton.setEnabled(False)
        self.ui.testResultLabel.setText(TESTING_MESSAGE)
        # A new object: changing the saved one would let a later commit store edits the user cancelled.
        self._on_test(Connection(**values), partial(self._show_test_result, self._test_id))

    def _show_test_result(self, test_id: int, message: str) -> None:
        if test_id != self._test_id:  # the form was edited since: this is about older values
            return
        self.ui.testButton.setEnabled(True)
        self.ui.testResultLabel.setText(message)

    def _reset_test(self) -> None:
        """Forget the last test: its result says nothing about the values typed now."""
        self._test_id += 1
        self.ui.testButton.setEnabled(True)
        self.ui.testResultLabel.clear()

    def save_connection_clicked(self):
        values = self._read_form()
        if values is None:
            return
        is_create = not self.current_connection
        current_connection = self.current_connection or Connection()
        for name, value in values.items():
            setattr(current_connection, name, value)

        res, error = add_or_edit_connections(current_connection, is_create)
        if res:
            self.close()
            if is_create:
                self.parent().ui.connectionList.addItem(current_connection.name, current_connection.id)
            else:
                self.parent().ui.connectionList.setItemText(self.connection_index, current_connection.name)
            QMessageBox.information(self, "Alert", "Success", QMessageBox.StandardButton.Ok)
            return
        logger.error("saving connection %r failed: %s", current_connection.name, error)
        QMessageBox.information(self, "Alert", "Failed", QMessageBox.StandardButton.Ok)

    def ssh_private_key_clicked(self):
        file_name = self._open_file_dialog("please select the private key")
        self.ui.sshPrivateKeyLineEdit.setText(file_name)

    def ssl_public_key_clicked(self):
        file_name = self._open_file_dialog("please select the public key")
        self.ui.sslPublicKeylLineEdit.setText(file_name)

    def ssl_private_key_clicked(self):
        file_name = self._open_file_dialog("please select the private key")
        self.ui.sslPrivateKeylineEdit.setText(file_name)

    def ssl_authority_clicked(self):
        file_name = self._open_file_dialog("please select the authority key")
        self.ui.sslAuthorityLineEdit.setText(file_name)

    def _open_file_dialog(self, title):
        platform = sys.platform
        path = "./"
        if platform.startswith("linux"):
            path = "~/Downloads"
        elif platform.startswith("win"):
            path = "C:/"
        elif platform.startswith("darwin"):
            path = "~/Downloads"
        file_path, _ = QFileDialog.getOpenFileName(self, title, path, "")
        return file_path
