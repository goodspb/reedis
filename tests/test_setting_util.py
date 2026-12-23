import os

from util.setting_util import SETTING_DIR_ENV, get_user_setting_dir


def test_uses_env_override_and_creates_dir(tmp_path, monkeypatch):
    target = tmp_path / "nested" / "home"
    monkeypatch.setenv(SETTING_DIR_ENV, str(target))

    result = get_user_setting_dir()

    assert result == os.path.join(str(target), "")
    assert target.is_dir()


def test_existing_dir_is_reused(tmp_path, monkeypatch):
    monkeypatch.setenv(SETTING_DIR_ENV, str(tmp_path))
    assert get_user_setting_dir() == get_user_setting_dir()


def test_defaults_to_home_dot_reedis(tmp_path, monkeypatch):
    monkeypatch.delenv(SETTING_DIR_ENV, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # Windows

    assert get_user_setting_dir() == os.path.join(str(tmp_path), ".reedis", "")
