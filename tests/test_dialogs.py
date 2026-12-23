import pytest

from core import database_handler as dbh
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


@pytest.mark.parametrize("key_type", ["string", "list", "hash", "set", "zset", "stream"])
def test_add_key_creates_key_of_type(connected, fake_redis, qtbot, key_type):
    dialog = AddKeyDialog(fake_redis, on_added=connected.keys.refresh, parent=connected)
    qtbot.addWidget(dialog)
    dialog.ui.keyNameInput.setText("new")
    dialog.ui.keyTypeList.setCurrentText(key_type)

    dialog.save_key_clicked()

    assert fake_redis.type("new") == key_type.encode()
    assert "new" in key_list(connected)


def test_add_key_without_connection_warns(connected, qtbot, no_message_boxes):
    dialog = AddKeyDialog(None, on_added=connected.keys.refresh, parent=connected)
    qtbot.addWidget(dialog)
    dialog.save_key_clicked()
    assert no_message_boxes == ["warning"]


# --- AddMemberDialog ------------------------------------------------------------------------


def _member_dialog(connected, fake_redis, qtbot, key, key_type):
    dialog = AddMemberDialog(
        fake_redis, {"key": key, "type": key_type}, on_added=connected.content.refresh, parent=connected
    )
    qtbot.addWidget(dialog)
    return dialog


def test_add_member_list(connected, fake_redis, qtbot):
    fake_redis.rpush("l", "a")
    connected.keys.search()
    open_key(connected, "l")
    dialog = _member_dialog(connected, fake_redis, qtbot, "l", "list")
    dialog.ui.ValueTextEdit.setPlainText("b")

    dialog.save_member_clicked()

    assert fake_redis.lrange("l", 0, -1) == [b"a", b"b"]
    assert table_rows(connected) == [["a"], ["b"]]


def test_add_member_hash(connected, fake_redis, qtbot):
    dialog = _member_dialog(connected, fake_redis, qtbot, "h", "hash")
    dialog.ui.FieldInput.setText("f")
    dialog.ui.ValueTextEdit.setPlainText("v")
    dialog.save_member_clicked()
    assert fake_redis.hget("h", "f") == b"v"


def test_add_member_set(connected, fake_redis, qtbot):
    dialog = _member_dialog(connected, fake_redis, qtbot, "s", "set")
    dialog.ui.ValueTextEdit.setPlainText("m")
    dialog.save_member_clicked()
    assert fake_redis.smembers("s") == {b"m"}


def test_add_member_zset(connected, fake_redis, qtbot):
    dialog = _member_dialog(connected, fake_redis, qtbot, "z", "zset")
    dialog.ui.ScoreInput.setText("2.5")
    dialog.ui.ValueTextEdit.setPlainText("m")
    dialog.save_member_clicked()
    assert fake_redis.zscore("z", "m") == 2.5


@pytest.mark.parametrize(
    ("value", "expected"),
    [('{"a": "1"}', {b"a": b"1"}), ('["x", "y"]', {b"0": b"x", b"1": b"y"})],
)
def test_add_member_stream(connected, fake_redis, qtbot, value, expected):
    dialog = _member_dialog(connected, fake_redis, qtbot, "x", "stream")
    dialog.ui.IdInput.setText("*")
    dialog.ui.ValueTextEdit.setPlainText(value)

    dialog.save_member_clicked()

    ((_, fields),) = fake_redis.xrange("x")
    assert fields == expected


def test_add_member_stream_rejects_invalid_json(connected, fake_redis, qtbot, monkeypatch):
    from dialog import add_member_dialog

    warnings = []
    monkeypatch.setattr(add_member_dialog.QMessageBox, "warning", lambda *a, **k: warnings.append(a))
    dialog = _member_dialog(connected, fake_redis, qtbot, "x", "stream")
    dialog.ui.ValueTextEdit.setPlainText("not json")

    dialog.save_member_clicked()

    assert warnings
    assert not fake_redis.exists("x")


@pytest.mark.parametrize("key_type", ["list", "hash", "set", "zset", "stream"])
def test_add_member_hides_irrelevant_inputs(connected, fake_redis, qtbot, key_type):
    dialog = _member_dialog(connected, fake_redis, qtbot, "k", key_type)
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
