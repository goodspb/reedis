"""Draw the 1024x1024 master app icon: a purple rounded tile with a white "RE".

Layout follows the macOS icon grid (824 px tile, 100 px margin, soft shadow) so it sits right next to
other apps. Run on macOS (the font is Helvetica Neue), then regenerate the platform icons:

    uv run python script/render_icon.py && bash script/make_icons.sh
"""

import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath

OUTPUT = Path(__file__).resolve().parent.parent / "resource" / "icons" / "icon-1024.png"

CANVAS = 1024
MARGIN = 100
CORNER_RADIUS = 185
TILE_TOP_COLOR = "#7B4BE0"  # gradient runs top-left to bottom-right
TILE_BOTTOM_COLOR = "#4A2BB0"
TEXT = "RE"
TEXT_COLOR = "#FFFFFF"
TEXT_FONT = "Helvetica Neue"
TEXT_PIXEL_SIZE = 400
TEXT_OPTICAL_OFFSET = 8  # capitals look high when centred on their box; nudge down
SHADOW_STEPS = 24
SHADOW_ALPHA = 3
HIGHLIGHT_ALPHA = 46  # soft light across the top of the tile
HIGHLIGHT_HEIGHT = 420


def render() -> QImage:
    image = QImage(CANVAS, CANVAS, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    tile = QRectF(MARGIN, MARGIN, CANVAS - 2 * MARGIN, CANVAS - 2 * MARGIN)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, SHADOW_ALPHA))
    for step in range(SHADOW_STEPS, 0, -1):  # stacked translucent layers = soft shadow, heavier below
        spread = tile.adjusted(-step * 0.6, -step * 0.2, step * 0.6, step * 1.1)
        painter.drawRoundedRect(spread, CORNER_RADIUS + step, CORNER_RADIUS + step)

    shape = QPainterPath()
    shape.addRoundedRect(tile, CORNER_RADIUS, CORNER_RADIUS)
    fill = QLinearGradient(tile.topLeft(), tile.bottomRight())
    fill.setColorAt(0, QColor(TILE_TOP_COLOR))
    fill.setColorAt(1, QColor(TILE_BOTTOM_COLOR))
    painter.fillPath(shape, fill)
    highlight = QLinearGradient(0, MARGIN, 0, MARGIN + HIGHLIGHT_HEIGHT)
    highlight.setColorAt(0, QColor(255, 255, 255, HIGHLIGHT_ALPHA))
    highlight.setColorAt(1, QColor(255, 255, 255, 0))
    painter.fillPath(shape, highlight)

    font = QFont(TEXT_FONT)
    font.setPixelSize(TEXT_PIXEL_SIZE)
    font.setWeight(QFont.Weight.Black)
    painter.setFont(font)
    painter.setPen(QColor(TEXT_COLOR))
    painter.drawText(tile.translated(0, TEXT_OPTICAL_OFFSET), Qt.AlignmentFlag.AlignCenter, TEXT)
    painter.end()
    return image


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    if not render().save(str(OUTPUT)):
        sys.exit(f"could not write {OUTPUT}")
    print(f"wrote {OUTPUT}")
