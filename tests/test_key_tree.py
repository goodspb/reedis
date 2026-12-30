"""The key list as a tree: keys grouped into folders by ":"."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QStyleOptionViewItem

from core.key_path import MAX_FOLDER_DEPTH, split_key
from tests.conftest import key_index, key_indexes, key_list
from window import feedback, key_panel
from window.key_tree import FOLDER_ROLE


@pytest.fixture(autouse=True)
def warnings(monkeypatch) -> list[str]:
    shown = []
    monkeypatch.setattr(feedback, "warn", lambda _window, message: shown.append(message))
    return shown


# --- splitting --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "segments"),
    [
        (b"plain", [b"plain"]),
        (b"user:1:name", [b"user", b"1", b"name"]),
        (b":1:views.home", [b":1", b"views.home"]),  # Django with the default, empty KEY_PREFIX
        (b"a::b", [b"a", b":b"]),
        (b"a:", [b"a:"]),
        (b"a:b::", [b"a", b"b::"]),
        (b":", [b":"]),
        (b"::", [b"::"]),
        (b"", [b""]),
        (b"\xff:\x00", [b"\xff", b"\x00"]),
    ],
)
def test_split_key(key, segments):
    assert split_key(key) == segments
    assert b":".join(split_key(key)) == key


def test_split_key_limits_the_depth():
    key = b":".join([b"x"] * 1000)
    assert len(split_key(key)) == MAX_FOLDER_DEPTH + 1
    assert b":".join(split_key(key)) == key


# --- the tree ---------------------------------------------------------------------------------


def _load(w, r, *keys) -> None:
    r.mset(dict.fromkeys(keys, "v"))
    w.keys.search()


def _label(w, index) -> str:
    """The text the view paints for ``index``."""
    option = QStyleOptionViewItem()
    w.ui.keyList.itemDelegate().initStyleOption(option, index)
    return option.text


def _tree(w, parent=None) -> list:
    """Nested [folder, children] pairs and key labels, as painted."""
    model = w.ui.keyList.model()
    parent = parent if parent is not None else w.ui.keyList.rootIndex()
    nodes = []
    for row in range(model.rowCount(parent)):
        index = model.index(row, 0, parent)
        is_folder = index.data(FOLDER_ROLE) is not None
        nodes.append([_label(w, index), _tree(w, index)] if is_folder else _label(w, index))
    return nodes


def _folder(w, path: bytes, parent=None):
    model = w.ui.keyList.model()
    parent = parent if parent is not None else w.ui.keyList.rootIndex()
    for row in range(model.rowCount(parent)):
        index = model.index(row, 0, parent)
        if index.data(FOLDER_ROLE) == path:
            return index
        found = _folder(w, path, index)
        if found is not None:
            return found
    return None


def test_keys_are_grouped_with_folders_first_and_sorted(connected, fake_redis):
    _load(connected, fake_redis, "zeta", "alpha", "user", "user:2", "user:1:name", ":1:home")
    assert _tree(connected) == [[":1", ["home"]], ["user", [["1", ["name"]], "2"]], "alpha", "user", "zeta"]


def test_keys_have_an_icon_in_the_tree_only(connected, fake_redis):
    """In the tree it lines keys up with the folders beside them; the flat list has none to line up with."""
    _load(connected, fake_redis, "a:1", "b")
    _rename(connected, "b", "c")
    assert all(not index.data(Qt.ItemDataRole.DecorationRole).isNull() for index in key_indexes(connected))

    connected.ui.treeCheckBox.click()
    assert all(index.data(Qt.ItemDataRole.DecorationRole) is None for index in key_indexes(connected))


def test_later_pages_join_existing_folders(connected, fake_redis):
    _load(connected, fake_redis, *(f"n:{i:03}" for i in range(150)))
    connected.ui.loadMoreKeyButton.click()
    assert _tree(connected) == [["n", [f"{i:03}" for i in range(150)]]]


def test_binary_keys_are_grouped_by_their_bytes(connected, fake_redis):
    fake_redis.mset({b"\xff:a": 1, b"\xfe:a": 1})
    connected.keys.search()
    assert _tree(connected) == [["\\xfe", ["a"]], ["\\xff", ["a"]]]


def test_opening_a_key_in_a_folder_uses_its_full_name(connected, fake_redis):
    _load(connected, fake_redis, "user:1:name")
    connected.ui.keyList.clicked.emit(key_index(connected, "user:1:name"))
    assert connected.content.shown_key["key"] == b"user:1:name"


def test_folders_can_not_be_opened_renamed_or_deleted(connected, fake_redis, monkeypatch):
    _load(connected, fake_redis, "user:1")
    folder = _folder(connected, b"user")
    menus = []
    monkeypatch.setattr(
        key_panel, "QMenu", type("Menu", (key_panel.QMenu,), {"exec": lambda self, *a: menus.append(self)})
    )

    connected.ui.keyList.setCurrentIndex(folder)
    connected.ui.keyList.clicked.emit(folder)
    connected.ui.keyList.doubleClicked.emit(folder)
    connected.ui.keyList.customContextMenuRequested.emit(connected.rect().topLeft())
    connected.keys.delete_selected()

    assert connected.content.shown_key is None
    assert not connected.ui.keyList.model().itemFromIndex(folder).isEditable()
    assert menus == []
    assert fake_redis.keys() == [b"user:1"]


# --- renaming ---------------------------------------------------------------------------------


def _rename(w, old: str, new: str) -> None:
    index = key_index(w, old)
    w.ui.keyList.setCurrentIndex(index)
    w.keys.begin_rename(index)
    w.ui.keyList.model().setData(index, new)


def test_renaming_moves_the_key_to_its_new_folder(connected, fake_redis):
    _load(connected, fake_redis, "a:1", "b:1")

    _rename(connected, "a:1", "b:0")

    assert sorted(fake_redis.keys()) == [b"b:0", b"b:1"]
    assert _tree(connected) == [["b", ["0", "1"]]]  # the emptied folder is gone
    assert connected.ui.keyList.currentIndex().data() == "b:0"


def test_a_renamed_key_can_be_renamed_again(connected, fake_redis):
    _load(connected, fake_redis, "a:1")
    _rename(connected, "a:1", "b:1")
    _rename(connected, "b:1", "a:1")
    assert fake_redis.keys() == [b"a:1"]
    assert _tree(connected) == [["a", ["1"]]]


def test_a_refused_rename_leaves_the_key_in_place(connected, fake_redis, warnings):
    _load(connected, fake_redis, "a:1", "b:1")
    _rename(connected, "a:1", "b:1")
    assert _tree(connected) == [["a", ["1"]], ["b", ["1"]]]
    assert len(warnings) == 1


# --- expanding --------------------------------------------------------------------------------


def _is_expanded(w, path: bytes) -> bool:
    return w.ui.keyList.isExpanded(_folder(w, path))


def test_expanded_folders_stay_expanded_after_a_reload(connected, fake_redis):
    _load(connected, fake_redis, "a:b:1", "a:b:2", "c:1")
    connected.ui.keyList.expand(_folder(connected, b"a"))
    connected.ui.keyList.expand(_folder(connected, b"a:b"))

    connected.ui.keyList.setCurrentIndex(key_index(connected, "a:b:1"))
    connected.keys.delete_selected()
    connected.keys.search()

    assert key_list(connected) == ["a:b:2", "c:1"]
    assert _is_expanded(connected, b"a") and _is_expanded(connected, b"a:b")
    assert not _is_expanded(connected, b"c")


def test_collapsed_folders_stay_collapsed_after_a_reload(connected, fake_redis):
    _load(connected, fake_redis, "a:1")
    connected.ui.keyList.expand(_folder(connected, b"a"))
    connected.ui.keyList.collapse(_folder(connected, b"a"))
    connected.keys.search()
    assert not _is_expanded(connected, b"a")


def test_search_results_are_expanded_only_while_searching(connected, fake_redis):
    _load(connected, fake_redis, "a:b:1", "c:1")
    connected.ui.searchInput.setText("b")
    connected.keys.search()
    assert _is_expanded(connected, b"a") and _is_expanded(connected, b"a:b")

    connected.ui.searchInput.clear()
    connected.keys.search()
    assert not _is_expanded(connected, b"a")


def test_expand_all_and_collapse_all_buttons(connected, fake_redis):
    _load(connected, fake_redis, "a:b:1", "c:1")
    paths = (b"a", b"a:b", b"c")

    connected.ui.expandAllButton.click()
    assert all(_is_expanded(connected, path) for path in paths)
    connected.keys.search()  # the choice survives a reload, like folders opened one by one
    assert all(_is_expanded(connected, path) for path in paths)

    connected.ui.collapseAllButton.click()
    assert not any(_is_expanded(connected, path) for path in paths)
    connected.keys.search()
    assert not any(_is_expanded(connected, path) for path in paths)


def test_expand_and_collapse_need_the_tree(connected):
    buttons = (connected.ui.expandAllButton, connected.ui.collapseAllButton)
    assert all(button.isEnabled() for button in buttons)
    connected.ui.treeCheckBox.click()
    assert not any(button.isEnabled() for button in buttons)
    connected.ui.treeCheckBox.click()
    assert all(button.isEnabled() for button in buttons)


# --- the flat list ----------------------------------------------------------------------------


def test_the_tree_can_be_switched_off_and_on(connected, fake_redis, monkeypatch):
    _load(connected, fake_redis, "a:1", "a:2", "b")
    monkeypatch.setattr(key_panel, "get_keys", None)  # regrouping must not ask Redis again

    connected.ui.treeCheckBox.click()
    assert sorted(_tree(connected)) == ["a:1", "a:2", "b"]

    connected.ui.treeCheckBox.click()
    assert _tree(connected) == [["a", ["1", "2"]], "b"]


def test_renaming_in_the_flat_list_keeps_the_row(connected, fake_redis):
    _load(connected, fake_redis, "a:1", "z")
    connected.ui.treeCheckBox.click()
    row = key_list(connected).index("a:1")
    _rename(connected, "a:1", "x:1")
    assert key_list(connected)[row] == "x:1"
    assert fake_redis.exists("x:1")


def test_binary_key_is_shown_without_a_folder_of_control_characters(connected, fake_redis):
    fake_redis.set(b"\x01:\xff", "v")
    connected.keys.refresh()
    (index,) = key_indexes(connected)
    option = QStyleOptionViewItem()
    connected.ui.keyList.itemDelegate().initStyleOption(option, index)

    assert index.data() == "\\x01:\\xff"
    assert option.text == "\\xff"
