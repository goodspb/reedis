import pytest
from PySide6.QtWidgets import QDialog, QMessageBox

from core import database_handler as dbh
from core.key_writer import NewMember
from dialog import add_or_edit_connection_dialog as conn_dlg
from dialog.add_key_dialog import AddKeyDialog
from dialog.add_member_dialog import AddMemberDialog
from dialog.contact_dialog import ContactDialog
from tests.conftest import key_list, open_key, table_rows


@pytest.fixture
def no_message_boxes(monkeypatch):
    calls = []
    for name in ("information", "warning"):
        monkeypatch.setattr(conn_dlg.QMessageBox, name, lambda *a, _n=name, **k: calls.append(_n))
    return calls


# --- AddKeyDialog ---------------------------------------------------------------------------


def _key_dialog(qtbot, submitted):
    dialog = AddKeyDialog(on_submit=lambda name, key_type: submitted.append((name, key_type)))
    qtbot.addWidget(dialog)
    return dialog


@pytest.mark.parametrize("key_type", ["string", "list", "hash", "set", "zset", "stream"])
def test_add_key_dialog_submits_name_and_type(qtbot, key_type):
    submitted = []
    dialog = _key_dialog(qtbot, submitted)
    dialog.ui.keyNameInput.setText("new")
    dialog.ui.keyTypeList.setCurrentText(key_type)

    dialog.accept()

    assert submitted == [("new", key_type)]
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_add_key_dialog_requires_a_name(qtbot, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    submitted = []
    dialog = _key_dialog(qtbot, submitted)

    dialog.accept()

    assert warnings and submitted == []
    assert dialog.result() != QDialog.DialogCode.Accepted


@pytest.mark.parametrize("key_type", ["string", "list", "hash", "set", "zset", "stream"])
def test_create_key_from_panel_writes_and_lists_it(connected, fake_redis, key_type):
    connected.keys.create_key("new", key_type)

    assert fake_redis.type("new") == key_type.encode()
    assert "new" in key_list(connected)


# --- AddMemberDialog ------------------------------------------------------------------------


def _member_dialog(qtbot, key_type, submitted):
    dialog = AddMemberDialog(key_type, on_submit=submitted.append)
    qtbot.addWidget(dialog)
    return dialog


@pytest.mark.parametrize(
    ("key_type", "inputs", "expected"),
    [
        ("list", {"ValueTextEdit": "b"}, NewMember(value="b")),
        ("hash", {"FieldInput": "f", "ValueTextEdit": "v"}, NewMember(value="v", field="f")),
        ("set", {"ValueTextEdit": "m"}, NewMember(value="m")),
        ("zset", {"ScoreInput": "2.5", "ValueTextEdit": "m"}, NewMember(value="m", score="2.5")),
        ("stream", {"IdInput": "*", "ValueTextEdit": '{"a": "1"}'}, NewMember(value='{"a": "1"}', stream_id="*")),
    ],
)
def test_add_member_dialog_submits_inputs(qtbot, key_type, inputs, expected):
    submitted = []
    dialog = _member_dialog(qtbot, key_type, submitted)
    for name, text in inputs.items():
        widget = getattr(dialog.ui, name)
        (widget.setPlainText if name == "ValueTextEdit" else widget.setText)(text)

    dialog.accept()

    assert submitted == [expected]


def test_add_member_dialog_rejects_invalid_stream_json(qtbot, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    submitted = []
    dialog = _member_dialog(qtbot, "stream", submitted)
    dialog.ui.ValueTextEdit.setPlainText("not json")

    dialog.accept()

    assert warnings and submitted == []
    assert dialog.result() != QDialog.DialogCode.Accepted


def test_add_member_from_panel_writes_and_reloads(connected, fake_redis):
    fake_redis.rpush("l", "a")
    connected.keys.search()
    open_key(connected, "l")

    connected.content.add_member(NewMember(value="b"))

    assert fake_redis.lrange("l", 0, -1) == [b"a", b"b"]
    assert table_rows(connected) == [["a"], ["b"]]


@pytest.mark.parametrize("key_type", ["list", "hash", "set", "zset", "stream"])
def test_add_member_hides_irrelevant_inputs(qtbot, key_type):
    dialog = _member_dialog(qtbot, key_type, [])
    dialog.show()
    visible = {
        "field": dialog.ui.FieldInput.isVisible(),
        "score": dialog.ui.ScoreInput.isVisible(),
        "id": dialog.ui.IdInput.isVisible(),
    }
    expected = {"field": key_type == "hash", "score": key_type == "zset", "id": key_type == "stream"}
    assert visible == expected


# --- AddOrEditConnectionDialog --------------------------------------------------------------


def _fill_required(dialog, host="10.0.0.1", port="6380", name=""):
    dialog.ui.hostEdit.setText(host)
    dialog.ui.portEdit.setText(port)
    dialog.ui.sshTimeoutEdit.setText("30")
    dialog.ui.connectionNameEdit.setText(name)


def test_create_connection_adds_to_list(window, qtbot, no_message_boxes):
    dialog = conn_dlg.AddOrEditConnectionDialog(parent=window)
    qtbot.addWidget(dialog)
    _fill_required(dialog)

    dialog.save_connection_clicked()

    names = [c.name for c in dbh.get_connections()]
    assert "10.0.0.1:6380" in names  # name defaults to host:port
    assert window.ui.connectionList.itemText(window.ui.connectionList.count() - 1) == "10.0.0.1:6380"
    assert no_message_boxes == ["information"]


@pytest.mark.parametrize("timeout", ["", "abc", "0", "-5", "2.5"])
def test_invalid_ssh_timeout_is_refused(window, qtbot, no_message_boxes, timeout):
    """Regression: a non-number used to raise ValueError out of the save button."""
    before = len(dbh.get_connections())
    dialog = conn_dlg.AddOrEditConnectionDialog(parent=window)
    qtbot.addWidget(dialog)
    _fill_required(dialog)
    dialog.ui.sshTimeoutEdit.setText(timeout)

    dialog.save_connection_clicked()

    assert no_message_boxes == ["warning"]
    assert len(dbh.get_connections()) == before


def test_ssh_timeout_is_saved(window, qtbot, no_message_boxes):
    dialog = conn_dlg.AddOrEditConnectionDialog(parent=window)
    qtbot.addWidget(dialog)
    _fill_required(dialog, name="slow-bastion")
    dialog.ui.sshTimeoutEdit.setText(" 7 ")

    dialog.save_connection_clicked()

    saved = next(c for c in dbh.get_connections() if c.name == "slow-bastion")
    assert saved.ssh_timeout == 7


def test_edit_connection_loads_and_saves(window, qtbot, no_message_boxes):
    existing = dbh.get_connections()[0]
    existing.ssh = True
    existing.ssh_host = "bastion"
    existing.ssh_port = "22"
    dbh.add_or_edit_connections(existing)

    dialog = conn_dlg.AddOrEditConnectionDialog(connection_id=existing.id, connection_index=0, parent=window)
    qtbot.addWidget(dialog)
    assert dialog.ui.hostEdit.text() == existing.host
    assert dialog.ui.sshCheckBox.isChecked()
    assert dialog.ui.sshHostEdit.text() == "bastion"

    dialog.ui.connectionNameEdit.setText("renamed")
    dialog.save_connection_clicked()

    assert dbh.get_connection(existing.id).name == "renamed"
    assert window.ui.connectionList.itemText(0) == "renamed"


def test_toggling_ssh_shows_its_section(window, qtbot):
    dialog = conn_dlg.AddOrEditConnectionDialog(parent=window)
    qtbot.addWidget(dialog)
    dialog.show()
    assert not dialog.ui.sshWidget.isVisible()

    dialog.ui.sshCheckBox.setChecked(True)
    assert dialog.ui.sshWidget.isVisible()

    dialog.ui.sshCheckBox.setChecked(False)
    assert not dialog.ui.sshWidget.isVisible()


def test_file_picker_fills_private_key(window, qtbot, monkeypatch):
    monkeypatch.setattr(conn_dlg.QFileDialog, "getOpenFileName", lambda *a, **k: ("/keys/id_rsa", ""))
    dialog = conn_dlg.AddOrEditConnectionDialog(parent=window)
    qtbot.addWidget(dialog)

    dialog.ssh_private_key_clicked()

    assert dialog.ui.sshPrivateKeyLineEdit.text() == "/keys/id_rsa"


def test_ssl_public_key_is_saved(window, qtbot, no_message_boxes):
    dialog = conn_dlg.AddOrEditConnectionDialog(parent=window)
    qtbot.addWidget(dialog)
    _fill_required(dialog, name="tls")
    dialog.ui.sslPublicKeylLineEdit.setText("/certs/pub.pem")
    dialog.ui.sslPrivateKeylineEdit.setText("/certs/priv.pem")

    dialog.save_connection_clicked()

    saved = next(c for c in dbh.get_connections() if c.name == "tls")
    assert saved.ssl_public_key == "/certs/pub.pem"
    assert saved.ssl_private_key == "/certs/priv.pem"


def test_ssl_key_paths_are_loaded_into_their_own_fields(window, qtbot):
    existing = dbh.get_connections()[0]
    existing.ssl = True
    existing.ssl_public_key = "/certs/pub.pem"
    existing.ssl_private_key = "/certs/priv.pem"
    existing.ssl_authority = "/certs/ca.pem"
    dbh.add_or_edit_connections(existing)

    dialog = conn_dlg.AddOrEditConnectionDialog(connection_id=existing.id, parent=window)
    qtbot.addWidget(dialog)

    assert dialog.ui.sslPublicKeylLineEdit.text() == "/certs/pub.pem"
    assert dialog.ui.sslPrivateKeylineEdit.text() == "/certs/priv.pem"
    assert dialog.ui.sslAuthorityLineEdit.text() == "/certs/ca.pem"


def test_contact_dialog_builds(qtbot):
    dialog = ContactDialog()
    qtbot.addWidget(dialog)
