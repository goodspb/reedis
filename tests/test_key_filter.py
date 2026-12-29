"""The key search box: typing filters the loaded keys, Return searches the whole db."""

import pytest
from PySide6.QtCore import QItemSelectionModel, QPoint, QRect, Qt
from PySide6.QtTest import QTest

from tests.conftest import key_index, key_indexes
from window import key_panel


@pytest.fixture
def scans(monkeypatch) -> list[str]:
    """The pattern of every key listing sent to Redis."""
    patterns = []
    real = key_panel.get_keys

    def spy(r, cursor, match, count):
        patterns.append(match)
        return real(r, cursor, match, count)

    monkeypatch.setattr(key_panel, "get_keys", spy)
    return patterns


def _visible(w) -> list[str]:
    """The listed keys not hidden by the filter, themselves or with a folder."""
    view = w.ui.keyList

    def hidden(index) -> bool:
        while index.isValid():
            if view.isRowHidden(index.row(), index.parent()):
                return True
            index = index.parent()
        return False

    return [index.data() for index in key_indexes(w) if not hidden(index)]


def _load(w, r, *keys) -> None:
    r.mset(dict.fromkeys(keys, "v"))
    w.keys.refresh()


def _press_return(w) -> None:
    QTest.keyClick(w.ui.searchInput, Qt.Key.Key_Return)


@pytest.mark.parametrize("grouped", [True, False])
def test_typing_filters_without_asking_redis(connected, fake_redis, scans, grouped):
    connected.ui.treeCheckBox.setChecked(grouped)
    _load(connected, fake_redis, "user:1:name", "user:2:mail", "order:1", "plain")
    scans.clear()

    QTest.keyClicks(connected.ui.searchInput, "NAME")
    assert _visible(connected) == ["user:1:name"]  # any part, ignoring case

    connected.ui.searchInput.clear()
    assert sorted(_visible(connected)) == ["order:1", "plain", "user:1:name", "user:2:mail"]
    assert scans == []


@pytest.mark.parametrize(
    ("text", "shown"), [("r:1", ["user:1", "user:10"]), ("u*0", ["user:10"]), ("r:?0", ["user:10"]), ("[", [])]
)
def test_patterns_work_as_they_do_for_return(connected, fake_redis, text, shown):
    _load(connected, fake_redis, "user:1", "user:10", "other")
    connected.ui.searchInput.setText(text)
    assert _visible(connected) == shown


def test_matches_are_not_left_inside_closed_folders(connected, fake_redis):
    _load(connected, fake_redis, "a:b:hit", "a:c:x", "z:x")
    view, z = connected.ui.keyList, key_index(connected, "z:x").parent()
    view.expand(z)

    connected.ui.searchInput.setText("hit")
    folder = key_index(connected, "a:b:hit").parent()
    assert view.isExpanded(folder) and view.isExpanded(folder.parent())

    connected.ui.searchInput.clear()  # back to the folders the user had open
    assert not view.isExpanded(key_index(connected, "a:b:hit").parent().parent())
    assert view.isExpanded(key_index(connected, "z:x").parent())


def test_hidden_keys_are_no_longer_selected(connected, fake_redis):
    """Else "delete" would remove keys the user can not see."""
    _load(connected, fake_redis, "aa", "ab", "b")
    selection = connected.ui.keyList.selectionModel()
    for key in ("aa", "b"):
        selection.select(key_index(connected, key), QItemSelectionModel.SelectionFlag.Select)

    connected.ui.searchInput.setText("a")
    assert connected.keys.selected_keys() == [b"aa"]

    connected.ui.keyList.selectAll()
    assert sorted(connected.keys.selected_keys()) == [b"aa", b"ab"]


def test_load_more_continues_the_list_and_filters_the_new_keys(connected, fake_redis, scans):
    _load(connected, fake_redis, *(f"k{i:03}" for i in range(150)))
    connected.ui.searchInput.setText("9")
    connected.ui.loadMoreKeyButton.click()

    assert scans == ["*", "*"]
    assert sorted(_visible(connected)) == [f"k{i:03}" for i in range(150) if "9" in f"{i:03}"]


def test_return_searches_the_whole_db(connected, fake_redis, scans):
    _load(connected, fake_redis, *(f"k{i:03}" for i in range(150)))
    not_loaded = next(f"k{i:03}" for i in range(150) if f"k{i:03}" not in _visible(connected))
    connected.ui.searchInput.setText(not_loaded)
    assert _visible(connected) == []

    _press_return(connected)
    while connected.ui.loadMoreKeyButton.isEnabled():
        connected.ui.loadMoreKeyButton.click()

    assert _visible(connected) == [not_loaded]
    assert set(scans[1:]) == {f"*{not_loaded}*"}


def test_clearing_the_box_after_return_lists_every_key_again(connected, fake_redis):
    _load(connected, fake_redis, "a1", "a2", "b1")
    connected.ui.searchInput.setText("a")
    _press_return(connected)
    connected.ui.searchInput.setText("a2")  # narrows down the results
    assert _visible(connected) == ["a2"]

    connected.ui.searchInput.clear()
    assert _visible(connected) == ["a1", "a2", "b1"]


def test_the_filter_survives_a_reload_and_switching_the_tree_off(connected, fake_redis):
    _load(connected, fake_redis, "a:1", "b:1")
    connected.ui.searchInput.setText("a:")
    connected.ui.refreshKeysButton.click()
    assert _visible(connected) == ["a:1"]
    connected.ui.treeCheckBox.click()
    assert _visible(connected) == ["a:1"]


def test_deleting_the_last_match_hides_its_folder(connected, fake_redis):
    _load(connected, fake_redis, "a:x", "a:y")
    connected.ui.searchInput.setText("x")
    folder = key_index(connected, "a:y").parent()
    assert not connected.ui.keyList.isRowHidden(folder.row(), folder.parent())
    connected.ui.keyList.setCurrentIndex(key_index(connected, "a:x"))

    connected.keys.delete_selected()

    folder = key_index(connected, "a:y").parent()
    assert connected.ui.keyList.isRowHidden(folder.row(), folder.parent())


def test_a_key_renamed_while_filtering_stays_in_sight(connected, fake_redis):
    _load(connected, fake_redis, "a:x", "b:y")
    connected.ui.searchInput.setText("x")
    index = key_index(connected, "a:x")
    connected.keys.begin_rename(index)
    connected.ui.keyList.model().setData(index, "b:z")

    assert fake_redis.exists("b:z")
    assert _visible(connected) == ["b:z"]  # though "b" was hidden and the new name does not match


def test_the_box_is_right_above_the_keys(connected):
    connected.show()
    box, keys = (
        QRect(widget.mapTo(connected, QPoint(0, 0)), widget.size())
        for widget in (connected.ui.searchInput, connected.ui.keyList)
    )
    assert (box.left(), box.width()) == (keys.left(), keys.width())
    assert box.bottom() < keys.top()
