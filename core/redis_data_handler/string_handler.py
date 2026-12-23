import json
import logging
import pprint

from PySide6.QtCore import QModelIndex

from core.codec import is_text, to_display
from core.redis_data_handler.redis_data_handler import RedisDataHandler
from core.safe_pickle import BlockedPickleError, safe_loads

logger = logging.getLogger(__name__)


def render_string(raw: bytes, view: str) -> tuple[str, bool]:
    """Text to show for a string value in the given view, and whether saving that text back is lossless."""
    if view == "Json" and is_text(raw):
        try:
            return json.dumps(json.loads(raw), indent=4, ensure_ascii=False), True
        except ValueError:
            logger.info("value is not valid JSON; showing it raw")
    elif view == "Django":
        try:
            # A representation of the object, not the value: never editable.
            return pprint.pformat(safe_loads(raw)), False
        except BlockedPickleError as error:
            notice = f"# Pickle not loaded: it references {error.global_name}, which Reedis does not load for safety."
            return f"{notice}\n\n{to_display(raw)}", False
        except Exception:
            logger.info("value is not a Django pickle; showing it raw", exc_info=True)
    return to_display(raw), is_text(raw)


class StringHandler(RedisDataHandler):
    def update_content(self, key: bytes, *args, **kw):
        ui = self.window.ui
        ui.stackedContents.setCurrentIndex(1)
        raw = self.r.get(key) or b""
        ui.sizeLabel.setText(f"Size: {len(raw)}")
        text, editable = render_string(raw, ui.contentTypeList.currentText())
        # setPlainText: setText would interpret values that look like HTML.
        ui.contentStrEdit.setPlainText(text)
        ui.contentStrEdit.setReadOnly(not editable)

    def delete_content(self, key: bytes, row: int):
        return

    def edit_content(self, key: bytes, index: QModelIndex, old_row: list):
        return
