import os

SETTING_DIR_ENV = "REEDIS_HOME"
DEFAULT_SETTING_DIR = os.path.join("~", ".reedis")


def get_user_setting_dir() -> str:
    """Return the settings directory (with trailing separator), creating it if needed.

    Override the location with the ``REEDIS_HOME`` environment variable.
    """
    setting_dir = os.path.expanduser(os.environ.get(SETTING_DIR_ENV) or DEFAULT_SETTING_DIR)
    os.makedirs(setting_dir, exist_ok=True)
    return os.path.join(setting_dir, "")
