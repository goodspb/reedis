"""Non-UTF-8 keys and values must never be rewritten through their display text."""

import pickle

from PySide6.QtCore import Qt

from tests.conftest import key_list, open_key, table_rows

BIN = b"\xff\xfe"
BIN_SHOWN = "\\xff\\xfe"


def _editable(model, row, column=0) -> bool:
    return bool(model.flags(model.index(row, column)) & Qt.ItemFlag.ItemIsEditable)


def _select_cell(w, row, column=0):
    w.ui.contentTable.setCurrentIndex(w.ui.contentTable.model().index(row, column))


def _edit_cell(w, row, column, text):
    model = w.ui.contentTable.model()
    index = model.index(row, column)
    w.content.begin_edit(index)
    model.setData(index, text)


def _edit_key(w, row, text):
    model = w.ui.keyList.model()
    index = model.index(row, 0)
    w.keys.begin_rename(index)
    model.setData(index, text)


# --- keys -----------------------------------------------------------------------------------


def test_binary_key_is_shown_escaped_and_opens(connected, fake_redis):
    fake_redis.set(b"bin" + BIN, "v")
    connected.keys.search()

    assert key_list(connected) == ["bin" + BIN_SHOWN]
    open_key(connected, "bin" + BIN_SHOWN)
    assert connected.ui.contentStrEdit.toPlainText() == "v"


def test_binary_key_delete_targets_exact_key(connected, fake_redis):
    fake_redis.set(b"k" + BIN, "v")
    fake_redis.set(b"k", "other")  # what the old lossy decode would have targeted
    connected.keys.search()
    row = key_list(connected).index("k" + BIN_SHOWN)
    connected.ui.keyList.setCurrentIndex(connected.ui.keyList.model().index(row, 0))

    connected.keys.delete_selected()

    assert not fake_redis.exists(b"k" + BIN)
    assert fake_redis.get(b"k") == b"other"


def test_binary_key_is_not_editable(connected, fake_redis):
    fake_redis.set(BIN, "v")
    connected.keys.search()
    assert not _editable(connected.ui.keyList.model(), 0)


def test_rename_key_twice_uses_new_name(connected, fake_redis):
    fake_redis.set("a", "v")
    connected.keys.search()

    _edit_key(connected, 0, "b")
    _edit_key(connected, 0, "c")

    assert fake_redis.get("c") == b"v"
    assert fake_redis.keys() == [b"c"]


# --- strings --------------------------------------------------------------------------------


def test_binary_string_is_read_only_and_save_keeps_bytes(connected, fake_redis):
    fake_redis.set("s", BIN)
    connected.keys.search()
    open_key(connected, "s")
    assert connected.ui.contentStrEdit.toPlainText() == BIN_SHOWN
    assert connected.ui.contentStrEdit.isReadOnly()

    connected.ui.ttlShowEditInput.setText("100")
    connected.content.save()

    assert fake_redis.get("s") == BIN
    assert 0 < fake_redis.ttl("s") <= 100


def test_django_view_shows_object_read_only(connected, fake_redis):
    payload = pickle.dumps({"a": 1})
    fake_redis.set("d", payload)
    connected.keys.search()
    connected.ui.contentTypeList.setCurrentText("Pickle")
    open_key(connected, "d")

    assert connected.ui.contentStrEdit.toPlainText() == "{'a': 1}"
    assert connected.ui.contentStrEdit.isReadOnly()

    connected.content.save()
    assert fake_redis.get("d") == payload


def test_text_string_editable_after_viewing_binary(connected, fake_redis):
    fake_redis.set("bin", BIN)
    fake_redis.set("txt", "hello")
    connected.keys.search()
    open_key(connected, "bin")
    open_key(connected, "txt")
    assert not connected.ui.contentStrEdit.isReadOnly()


def test_size_label_counts_bytes(connected, fake_redis):
    fake_redis.set("s", "é")
    connected.keys.search()
    open_key(connected, "s")
    assert connected.ui.sizeLabel.text() == "Size: 2"


# --- collections ----------------------------------------------------------------------------


def test_binary_hash_value_survives_field_rename(connected, fake_redis):
    fake_redis.hset("h", "f", BIN)
    connected.keys.search()
    open_key(connected, "h")

    _edit_cell(connected, 0, 0, "g")

    assert fake_redis.hgetall("h") == {b"g": BIN}


def test_hash_field_renamed_twice(connected, fake_redis):
    fake_redis.hset("h", "f", BIN)
    connected.keys.search()
    open_key(connected, "h")

    _edit_cell(connected, 0, 0, "g")
    _edit_cell(connected, 0, 0, "h2")

    assert fake_redis.hgetall("h") == {b"h2": BIN}


def test_binary_cells_are_read_only(connected, fake_redis):
    fake_redis.hset("h", BIN, "text")
    connected.keys.search()
    open_key(connected, "h")
    model = connected.ui.contentTable.model()

    assert table_rows(connected) == [[BIN_SHOWN, "text"]]
    assert not _editable(model, 0, 0)
    assert _editable(model, 0, 1)


def test_hash_value_edit_keeps_binary_field(connected, fake_redis):
    fake_redis.hset("h", BIN, "old")
    connected.keys.search()
    open_key(connected, "h")

    _edit_cell(connected, 0, 1, "new")

    assert fake_redis.hgetall("h") == {BIN: b"new"}


def test_delete_binary_hash_field(connected, fake_redis):
    fake_redis.hset("h", mapping={BIN: "x", "keep": "y"})
    connected.keys.search()
    open_key(connected, "h")
    row = [r[0] for r in table_rows(connected)].index(BIN_SHOWN)
    _select_cell(connected, row)

    connected.content.delete_current_row()

    assert fake_redis.hgetall("h") == {b"keep": b"y"}


def test_delete_binary_list_element(connected, fake_redis):
    fake_redis.rpush("l", BIN, "a")
    connected.keys.search()
    open_key(connected, "l")
    _select_cell(connected, 0)

    connected.content.delete_current_row()

    assert fake_redis.lrange("l", 0, -1) == [b"a"]


def test_list_delete_removes_only_selected_duplicate(connected, fake_redis):
    """Regression: LREM was called with the row number as its count."""
    fake_redis.rpush("l", "a", "b", "a", "a")
    connected.keys.search()
    open_key(connected, "l")
    _select_cell(connected, 2)

    connected.content.delete_current_row()

    assert fake_redis.lrange("l", 0, -1) == [b"a", b"b", b"a"]


def test_list_delete_first_row_with_duplicates(connected, fake_redis):
    fake_redis.rpush("l", "a", "b", "a")
    connected.keys.search()
    open_key(connected, "l")
    _select_cell(connected, 0)

    connected.content.delete_current_row()

    assert fake_redis.lrange("l", 0, -1) == [b"b", b"a"]


def test_delete_binary_set_member(connected, fake_redis):
    fake_redis.sadd("s", BIN, "keep")
    connected.keys.search()
    open_key(connected, "s")
    row = [r[0] for r in table_rows(connected)].index(BIN_SHOWN)
    _select_cell(connected, row)

    connected.content.delete_current_row()

    assert fake_redis.smembers("s") == {b"keep"}


def test_zset_binary_member_score_edit_and_delete(connected, fake_redis):
    fake_redis.zadd("z", {BIN: 1.0})
    connected.keys.search()
    open_key(connected, "z")
    assert table_rows(connected) == [[BIN_SHOWN, 1.0]]

    _edit_cell(connected, 0, 1, 2.5)
    assert fake_redis.zscore("z", BIN) == 2.5

    _select_cell(connected, 0)
    connected.content.delete_current_row()
    assert not fake_redis.exists("z")


def test_zset_header_matches_columns(connected, fake_redis):
    fake_redis.zadd("z", {"m": 1})
    connected.keys.search()
    open_key(connected, "z")
    model = connected.ui.contentTable.model()
    headers = [model.headerData(c, Qt.Orientation.Horizontal) for c in range(model.columnCount())]
    assert headers == ["Member", "Score"]


def test_list_delete_skips_when_list_changed_since_load(connected, fake_redis):
    fake_redis.rpush("l", "a", "b")
    connected.keys.search()
    open_key(connected, "l")
    fake_redis.lset("l", 1, "changed-elsewhere")
    _select_cell(connected, 1)

    connected.content.delete_current_row()

    assert fake_redis.lrange("l", 0, -1) == [b"a", b"changed-elsewhere"]
    assert table_rows(connected) == [["a"], ["changed-elsewhere"]]  # view refreshed


def test_json_view_falls_back_to_raw_for_invalid_json(connected, fake_redis):
    fake_redis.set("s", "not json")
    connected.keys.search()
    connected.ui.contentTypeList.setCurrentText("JSON")
    open_key(connected, "s")
    assert connected.ui.contentStrEdit.toPlainText() == "not json"
    assert not connected.ui.contentStrEdit.isReadOnly()


def test_django_view_falls_back_to_raw_for_non_pickle(connected, fake_redis):
    fake_redis.set("s", "plain")
    connected.keys.search()
    connected.ui.contentTypeList.setCurrentText("Pickle")
    open_key(connected, "s")
    assert connected.ui.contentStrEdit.toPlainText() == "plain"
    assert not connected.ui.contentStrEdit.isReadOnly()


def test_zset_member_rename_keeps_score(connected, fake_redis):
    fake_redis.zadd("z", {"m": 4.0})
    connected.keys.search()
    open_key(connected, "z")

    _edit_cell(connected, 0, 0, "n")

    assert fake_redis.zrange("z", 0, -1, withscores=True) == [(b"n", 4.0)]


def test_django_view_blocks_unsafe_pickle(connected, fake_redis):
    payload = b"cos\nsystem\n(S'echo pwned'\ntR."
    fake_redis.set("evil", payload)
    connected.keys.search()
    connected.ui.contentTypeList.setCurrentText("Pickle")
    open_key(connected, "evil")

    text = connected.ui.contentStrEdit.toPlainText()
    assert "os.system" in text
    assert "not loaded" in text
    assert connected.ui.contentStrEdit.isReadOnly()
