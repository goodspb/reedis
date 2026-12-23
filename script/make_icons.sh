#!/usr/bin/env bash
# Regenerate the app icons from the 1024x1024 master artwork (macOS: needs sips and iconutil).
#   resource/icons/icon-1024.png  ->  icons.icns (macOS), icons.ico (Windows), icon-512.png (Linux)
# Run it after changing the artwork: bash script/make_icons.sh
set -euo pipefail

ICONS_DIR="$(cd "$(dirname "$0")/.." && pwd)/resource/icons"
MASTER="$ICONS_DIR/icon-1024.png"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

resize() {  # resize <pixels> <output>
  sips -z "$1" "$1" "$MASTER" --out "$2" >/dev/null
}

# macOS: every size an .iconset holds, packed by Apple's own tool.
ICONSET="$WORK/Reedis.iconset"
mkdir "$ICONSET"
for size in 16 32 128 256 512; do
  resize "$size" "$ICONSET/icon_${size}x${size}.png"
  resize "$((size * 2))" "$ICONSET/icon_${size}x${size}@2x.png"
done
iconutil -c icns "$ICONSET" -o "$ICONS_DIR/icons.icns"

# Windows: one .ico with the sizes Explorer, the taskbar and the title bar pick from.
ICO_SIZES=(16 24 32 48 64 128 256)
for size in "${ICO_SIZES[@]}"; do
  resize "$size" "$WORK/ico-$size.png"
done
python3 - "$ICONS_DIR/icons.ico" "${ICO_SIZES[@]/#/$WORK/ico-}" <<'EOF'
"""Write an .ico whose entries are PNG images (supported since Windows Vista)."""
import struct
import sys

out, *pngs = sys.argv[1:]
images = [open(f"{p}.png", "rb").read() for p in pngs]
sizes = [int(p.rsplit("-", 1)[1]) for p in pngs]
header = struct.pack("<HHH", 0, 1, len(images))  # reserved, type 1 = icon, count
offset = len(header) + 16 * len(images)
entries, payload = b"", b""
for size, image in zip(sizes, images):
    dim = 0 if size >= 256 else size  # 0 means 256
    entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(image), offset + len(payload))
    payload += image
with open(out, "wb") as f:
    f.write(header + entries + payload)
EOF

# Linux: a square PNG for the desktop entry.
resize 512 "$ICONS_DIR/icon-512.png"

echo "icons written to $ICONS_DIR"
