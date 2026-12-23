"""The app icons load cleanly in Qt and carry the sizes each platform asks for (see script/make_icons.sh)."""

import struct
from pathlib import Path

import pytest
from PySide6.QtGui import QImageReader

from util.resource_util import app_icon

ICONS = Path(__file__).resolve().parent.parent / "resource" / "icons"
# Sizes Windows picks from for Explorer, the taskbar and the title bar.
ICO_SIZES = {16, 24, 32, 48, 64, 128, 256}


def _read_all(path: Path) -> list[tuple[int, int]]:
    reader = QImageReader(str(path))
    sizes = []
    for i in range(reader.imageCount()):
        reader.jumpToImage(i)
        image = reader.read()
        assert not image.isNull(), reader.errorString()
        sizes.append((image.width(), image.height()))
    return sizes


def _ico_entries(path: Path) -> set[tuple[int, int]]:
    data = path.read_bytes()
    _, kind, count = struct.unpack_from("<HHH", data)
    assert kind == 1, "not an icon file"
    entries = set()
    for i in range(count):
        width, height = struct.unpack_from("<BB", data, 6 + 16 * i)
        entries.add((width or 256, height or 256))  # 0 means 256
    return entries


def test_master_artwork_is_square_1024():
    assert _read_all(ICONS / "icon-1024.png") == [(1024, 1024)]


def test_macos_icns_loads_without_qt_warnings(qtlog):
    sizes = _read_all(ICONS / "icons.icns")

    assert not [r.message for r in qtlog.records], "Qt complained about icons.icns"
    assert (1024, 1024) in sizes
    assert all(w == h for w, h in sizes)


def test_windows_ico_has_standard_sizes():
    assert _ico_entries(ICONS / "icons.ico") == {(s, s) for s in ICO_SIZES}


@pytest.mark.parametrize("name", ["icon-512.png"])
def test_linux_icon_is_square(name):
    assert _read_all(ICONS / name) == [(512, 512)]


def test_app_icon_resolves_independently_of_working_directory(qapp, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # the .ui file's relative path breaks outside ui/
    assert (512, 512) in [(s.width(), s.height()) for s in app_icon().availableSizes()]


def test_main_window_shows_the_app_icon(window):
    assert not window.windowIcon().isNull()
    assert window.windowIcon().availableSizes(), "window icon did not load"


@pytest.mark.parametrize("script", ["nuitka.sh", "nuitka_linux.sh", "nuitka_windows.sh"])
def test_packages_include_the_window_icon(script):
    text = (ICONS.parent.parent / "script" / script).read_text()
    assert "--include-data-files=./resource/icons/icon-512.png=resource/icons/icon-512.png" in text


def test_missing_app_icon_is_logged(qapp, tmp_path, monkeypatch, caplog):
    from util import resource_util

    monkeypatch.setattr(resource_util, "APP_ICON_PATH", tmp_path / "gone.png")
    assert resource_util.app_icon().isNull()
    assert "app icon not found" in caplog.text


def test_macos_package_declares_qts_minimum_macos():
    """Info.plist's LSMinimumSystemVersion: older macOS then refuses up front instead of crashing."""
    text = (ICONS.parent.parent / "script" / "nuitka.sh").read_text()
    assert "MACOS_MIN_VERSION=14.4" in text  # Qt 6.12's floor
    assert "--macos-app-macos-min-version=$MACOS_MIN_VERSION" in text
