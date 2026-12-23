"""Files shipped with the app, located from the code (not the working directory), so packaged builds find them.

Packaging scripts must include each file listed here (``--include-data-files`` in script/nuitka*.sh).
"""

import logging
from pathlib import Path

from PySide6.QtGui import QIcon

RESOURCE_DIR = Path(__file__).resolve().parent.parent / "resource"
APP_ICON_PATH = RESOURCE_DIR / "icons" / "icon-512.png"

logger = logging.getLogger(__name__)


def app_icon() -> QIcon:
    if not APP_ICON_PATH.is_file():  # a packaging script forgot --include-data-files
        logger.warning("app icon not found at %s", APP_ICON_PATH)
        return QIcon()
    return QIcon(str(APP_ICON_PATH))
